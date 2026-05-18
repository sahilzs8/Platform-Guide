from typing import Optional, Dict, Any, List, Tuple
from app.services.logging_service import get_logger
import os
import pandas as pd
import asyncio
from datetime import datetime

from app.models.reconciliation_jobs import ReconciliationJob
from app.models.recon_configurations import ReconConfiguration
from app.utils.file_utils import FileUtils
from app.schemas.json_query import SQLCompatibleQuery
from app.etl_engine.reconciliation_engine import run_reconciliation_with_sql

logger = get_logger(__name__)

# Entity-level statuses produced by SQL recon (aligned with recon_engine / agent prompts)
_SQL_ENTITY_RECON_STATUSES = frozenset(
    {
        "Matched (Perfect)",
        "Matched (with Variance)",
        "Not Found-Table1",
        "Not Found-Table2",
    }
)


def _should_preserve_sql_recon_status(result_df: pd.DataFrame) -> bool:
    """True when recon_status uses only SQL entity labels — do not recompute from amounts."""
    if result_df.empty or "recon_status" not in result_df.columns:
        return False
    series = result_df["recon_status"].dropna()
    if series.empty:
        return False
    unique = set(series.astype(str).unique())
    return unique.issubset(_SQL_ENTITY_RECON_STATUSES)


def _remark_for_recon_status(status) -> str:
    if pd.isna(status):
        return ""
    s = str(status)
    if s == "Matched (Perfect)":
        return "Records found in both systems with matching amounts (within tolerance)"
    if s == "Matched (with Variance)":
        return "Records found in both systems with amount variance beyond tolerance"
    if s == "Matched":
        return "Records found in both systems with matching amounts (within tolerance)"
    if s == "Not Matched":
        return "Records found in both systems but amounts do not match"
    if s == "Not Found-Table1":
        return "Record exists in table2 but not found in table1"
    if s == "Not Found-Table2":
        return "Record exists in table1 but not found in table2"
    return "Unknown reconciliation status"


class ReconManager:
    """
    Comprehensive reconciliation job management class that handles job operations, 
    configurations, and local file lifecycle.
    """
    
    def __init__(self, job_record: ReconciliationJob, recon_config: ReconConfiguration, 
                 transformation_service=None, schema_service=None, header_service=None, 
                 configurations_repo=None):
        self.job_record = job_record
        self.recon_config = recon_config
        self.transformation_service = transformation_service
        self.schema_service = schema_service
        self.header_service = header_service
        self.configurations_repo = configurations_repo
        self.file_utils = FileUtils()
        
        # Local file path properties for job outputs
        self._job_results_path: Optional[str] = None
        self._job_summary_path: Optional[str] = None
        self._job_sql_query_path: Optional[str] = None
        self._job_run_summary_path: Optional[str] = None
        
        # Lazy-loaded configurations
        self._recon_config_data: Optional[Dict[str, Any]] = None
        self._file_configs: Optional[Dict[str, Any]] = None
    
    # === PROPERTY ACCESSORS ===

    @property
    def user_id(self) -> str:
        """Get user_id from job_record for multi-tenant file isolation"""
        return self.job_record.user_id

    @property
    def job_results_path(self) -> str:
        """Get local path for job results with user isolation"""
        if self._job_results_path is None:
            self._job_results_path = f"tmp/{self.user_id}/recon/{self.job_record.id}/results.csv"
        return self._job_results_path
    
    @property
    def job_summary_path(self) -> str:
        """Get local path for job summary with user isolation"""
        if self._job_summary_path is None:
            self._job_summary_path = f"tmp/{self.user_id}/recon/{self.job_record.id}/summary.csv"
        return self._job_summary_path
    
    @property
    def job_sql_query_path(self) -> str:
        """Get local path for SQL query with user isolation"""
        if self._job_sql_query_path is None:
            self._job_sql_query_path = f"tmp/{self.user_id}/recon/{self.job_record.id}/query.sql"
        return self._job_sql_query_path
    
    @property
    def job_run_summary_path(self) -> str:
        """Get local path for job run summary with user isolation"""
        if self._job_run_summary_path is None:
            self._job_run_summary_path = f"tmp/{self.user_id}/recon/{self.job_record.id}/run_summary.json"
        return self._job_run_summary_path
    
    # === CONFIGURATION LAZY LOADING ===
    
    async def _load_recon_config_data(self, db) -> Optional[Dict[str, Any]]:
        """
        Lazy load reconciliation configuration data from database.
        
        Args:
            db: Database session for configuration retrieval
            
        Returns:
            Reconciliation configuration data or None if not found
        """
        if self._recon_config_data is not None:
            return self._recon_config_data
            
        if not self.configurations_repo:
            logger.warning("Cannot load recon config: missing configurations_repo")
            return None
            
        try:
            # This would be implemented when we add application methods
            # For now, just return the config from the constructor
            self._recon_config_data = self.recon_config.config_data if hasattr(self.recon_config, 'config_data') else {}
            logger.info(f"Loaded recon config for job {self.job_record.id}")
            return self._recon_config_data
            
        except Exception as e:
            logger.error(f"Failed to load recon config: {e}")
            return None
    
    async def _load_file_configs(self, db) -> Optional[Dict[str, Any]]:
        """
        Lazy load file configurations from database.
        
        Args:
            db: Database session for configuration retrieval
            
        Returns:
            File configurations or None if not found
        """
        if self._file_configs is not None:
            return self._file_configs
            
        if not self.configurations_repo:
            logger.warning("Cannot load file configs: missing configurations_repo")
            return None
            
        try:
            # This would be implemented when we add application methods
            # For now, just return empty dict
            self._file_configs = {}
            logger.info(f"Loaded file configs for job {self.job_record.id}")
            return self._file_configs
            
        except Exception as e:
            logger.error(f"Failed to load file configs: {e}")
            return None
    
    # === RECONCILIATION ENGINE METHODS ===
    
    async def run_reconciliation(self, file1_config: dict, file2_config: dict, 
                               sql_query: dict, db=None) -> Tuple[Optional[pd.DataFrame], Optional[str]]:
        """
        Run reconciliation using the existing reconciliation engine and then post-process results.
        
        Args:
            file1_config: Configuration for first file
            file2_config: Configuration for second file
            sql_query: JSON SQL query for reconciliation
            db: Database session
            
        Returns:
            Tuple[Optional[pd.DataFrame], Optional[str]]: (result_df, error_message)
        """
        try:
            
            
            # Ensure job directories exist
            if not self.ensure_job_directories_exist():
                return None, "Failed to create job directories"
            
            # Extract SQL query from config
            if isinstance(sql_query, dict):
                # If it's a dict, extract the SQL query
                sql_query_str = sql_query.get("sql_query")
                if not sql_query_str:
                    return None, "No SQL query found in configuration"
            elif isinstance(sql_query, str):
                sql_query_str = sql_query
            else:
                return None, "Invalid SQL query format"
            
            # Prepare table DataFrame map for the reconciliation engine
            table_df_map = {
                "table1": file1_config.get("df", pd.DataFrame()),
                "table2": file2_config.get("df", pd.DataFrame())
            }
            
            # Use the SQL reconciliation engine
            result_df = run_reconciliation_with_sql(table_df_map, sql_query_str)
            logger.info(f"SQL reconciliation completed. Result: {len(result_df)} rows")
            
            # Post-process to add reconciliation status and standardize column names
            result_df = self._post_process_result(result_df)

            # Save results (using user-isolated directory)
            self._save_results(result_df, {"output_directory": f"tmp/{self.user_id}/recon/{self.job_record.id}"})

            return result_df, None
            
        except Exception as e:
            logger.error(f"Error in run_reconciliation: {str(e)}")
            return None, f"Reconciliation failed: {str(e)}"
    
    def run_reconciliation_sync(self, file1_config: dict, file2_config: dict, 
                              sql_query: dict, db=None) -> Tuple[Optional[pd.DataFrame], Optional[str]]:
        """
        Synchronous wrapper for run_reconciliation method.
        Uses asyncio to run the async method in sync contexts.

        Args:
            file1_config: Configuration for first file
            file2_config: Configuration for second file  
            sql_query: JSON SQL query for reconciliation
            db: Database session for configuration retrieval

        Returns:
            Tuple[Optional[pd.DataFrame], Optional[str]]: (DataFrame, error_message)
        """
        try:
            # Use asyncio to run the async method
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                result_df, error = loop.run_until_complete(
                    self.run_reconciliation(file1_config, file2_config, sql_query, db)
                )
                return result_df, error
            finally:
                loop.close()
        except Exception as e:
            logger.error(f"Error in run_reconciliation_sync: {e}")
            return None, f"Reconciliation failed: {str(e)}"
    
    def _post_process_result(self, result_df: pd.DataFrame) -> pd.DataFrame:
        """
        Post-process the SQL engine result: standardize columns; preserve SQL recon_status
        when it uses entity-level labels, otherwise recompute legacy Matched / Not Matched.
        """
        # Map JSON engine result columns to standardized column names
        column_mapping = {}
        
        # Find amount columns by pattern matching
        amount_columns = [col for col in result_df.columns if 'amount' in col.lower() or 'total' in col.lower()]
        if len(amount_columns) >= 2:
            column_mapping['sys_a_amount'] = amount_columns[0]
            column_mapping['sys_b_amount'] = amount_columns[1]
        elif len(amount_columns) == 1:
            column_mapping['sys_a_amount'] = amount_columns[0]
            column_mapping['sys_b_amount'] = amount_columns[0]
        
        # Try to identify join key column - look for common patterns
        join_key_columns = [col for col in result_df.columns if any(keyword in col.lower() for keyword in ['id', 'ref', 'order', 'key'])]
        if join_key_columns:
            column_mapping['txn_ref_id'] = join_key_columns[0]
        else:
            # Use the first column as join key if no obvious candidate
            column_mapping['txn_ref_id'] = result_df.columns[0] if len(result_df.columns) > 0 else None
        
        # Try to identify date columns
        date_columns = [col for col in result_df.columns if 'date' in col.lower() or 'time' in col.lower()]
        if len(date_columns) >= 2:
            column_mapping['sys_a_date'] = date_columns[0]
            column_mapping['sys_b_date'] = date_columns[1]
        elif len(date_columns) == 1:
            column_mapping['sys_a_date'] = date_columns[0]
            column_mapping['sys_b_date'] = date_columns[0]
        
        column_mapping['recon_status'] = 'recon_status'
        
        # Create a new DataFrame with standardized column names
        standardized_df = pd.DataFrame()
        
        # Map columns to standardized names
        for std_col, source_col in column_mapping.items():
            if source_col and source_col in result_df.columns:
                standardized_df[std_col] = result_df[source_col]
            else:
                standardized_df[std_col] = None
        
        # Add reconciliation status with improved logic
        def get_recon_status(row):
            # Check if we have a valid transaction reference
            has_txn_ref = not pd.isnull(row.get('txn_ref_id', None))
            
            # Get amounts, treating nulls as 0 for comparison
            amount1 = 0 if pd.isnull(row.get('sys_a_amount', None)) else (row['sys_a_amount'])
            amount2 = 0 if pd.isnull(row.get('sys_b_amount', None)) else (row['sys_b_amount'])
            
            # Check if records exist in each system
            has_sys_a = not pd.isnull(row.get('sys_a_amount', None))
            has_sys_b = not pd.isnull(row.get('sys_b_amount', None))
            
            if not has_txn_ref:
                return 'Not Found-Table1'
            elif has_sys_a and not has_sys_b:
                return 'Not Found-Table2'
            elif has_sys_b and not has_sys_a:
                return 'Not Found-Table1'
            elif has_sys_a and has_sys_b:
                # Both systems have data, check if amounts match
                if abs(amount1 - amount2) <= 1:  # Use small tolerance for floating point
                    return 'Matched'
                else:
                    return 'Not Matched'
            else:
                # Neither system has data
                return 'Not Found-Table1'

        if _should_preserve_sql_recon_status(result_df):
            # recon_status already mapped from result_df; keep SQL labels (Perfect / Variance / Not Found-*)
            pass
        else:
            standardized_df["recon_status"] = standardized_df.apply(get_recon_status, axis=1)

        standardized_df["remark"] = standardized_df["recon_status"].apply(_remark_for_recon_status)
        
        # Add original columns that weren't mapped
        for col in result_df.columns:
            if col not in column_mapping.values():
                standardized_df[f'original_{col}'] = result_df[col]
        
        # Log reconciliation statistics
        status_counts = standardized_df['recon_status'].value_counts()
        logger.info(f"Reconciliation statistics: {status_counts.to_dict()}")
        
        return standardized_df
    
    def _save_results(self, output_df: pd.DataFrame, output_config: dict) -> str:
        """
        Save reconciliation result to CSV file.
        
        Args:
            output_df: DataFrame to save
            output_config: Configuration for output
            
        Returns:
            str: Path where file was saved
        """
        logger.info("Saving reconciliation result to CSV")

        # Get output directory from config or use default (with user isolation)
        output_dir = output_config.get("output_directory", f"tmp/{self.user_id}/recon/{self.job_record.id}")
        os.makedirs(output_dir, exist_ok=True)

        # Generate default filename if not provided
        output_filename = output_config.get("output_filename")
        if not output_filename:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_filename = f"reconciliation_result_{self.job_record.id}_{timestamp}.csv"

        # Full path
        output_path = os.path.join(output_dir, output_filename)

        # Save as CSV
        output_df.to_csv(output_path, index=False)

        logger.info(f"Reconciliation result saved to: {output_path}")
        logger.info(f"Output columns: {list(output_df.columns)}")
        
        return output_path
    
    def _generate_reconciliation_metrics(self, result_df: pd.DataFrame) -> Dict[str, Any]:
        """
        Generate reconciliation metrics from result DataFrame.
        
        Args:
            result_df: Reconciliation result DataFrame
            
        Returns:
            Dict[str, Any]: Dictionary containing metrics
        """
        try:
            total_records = len(result_df)
            rs = result_df["recon_status"]
            matched_perfect_records = int((rs == "Matched (Perfect)").sum())
            matched_variance_records = int((rs == "Matched (with Variance)").sum())
            matched_legacy = int((rs == "Matched").sum())
            not_matched_records = int((rs == "Not Matched").sum())
            not_found_sys_a = int((rs == "Not Found-Table1").sum())
            not_found_sys_b = int((rs == "Not Found-Table2").sum())
            matched_records = (
                matched_perfect_records + matched_variance_records + matched_legacy
            )
            metrics = {
                "total_records": total_records,
                "matched_records": matched_records,
                "matched_perfect_records": matched_perfect_records,
                "matched_variance_records": matched_variance_records,
                "not_matched_records": not_matched_records,
                "not_found_sys_a": not_found_sys_a,
                "not_found_sys_b": not_found_sys_b,
                "match_percentage": (matched_records / total_records * 100)
                if total_records > 0
                else 0,
            }
            
            logger.info(f"Generated reconciliation metrics: {metrics}")
            return metrics
            
        except Exception as e:
            logger.error(f"Error generating reconciliation metrics: {e}")
            return {}
    
    def _create_summary_report(self, result_df: pd.DataFrame) -> pd.DataFrame:
        """
        Create a detailed summary report as a DataFrame for CSV export.
        
        Args:
            result_df: Reconciliation results dataframe
            
        Returns:
            pd.DataFrame: Summary report as DataFrame
        """
        try:
            metrics = self._generate_reconciliation_metrics(result_df)
            
            # Create summary DataFrame
            summary_data = {
                "metric": list(metrics.keys()),
                "value": list(metrics.values())
            }
            
            summary_df = pd.DataFrame(summary_data)
            
            # Add timestamp and job info
            summary_df['timestamp'] = datetime.now().isoformat()
            summary_df['job_id'] = self.job_record.id
            summary_df['job_name'] = self.job_record.job_name
            
            logger.info(f"Created summary report with {len(summary_df)} metrics")
            return summary_df
            
        except Exception as e:
            logger.error(f"Error creating summary report: {e}")
            return pd.DataFrame()
    
    # === UTILITY METHODS ===
    
    def ensure_job_directories_exist(self) -> bool:
        """
        Ensure all job directories exist for file operations with user isolation.

        Returns:
            bool: True if directories were created successfully
        """
        try:
            job_dir = f"tmp/{self.user_id}/recon/{self.job_record.id}"
            os.makedirs(job_dir, exist_ok=True)
            logger.info(f"Job directories ensured for job {self.job_record.id} (user: {self.user_id})")
            return True
        except Exception as e:
            logger.error(f"Failed to create job directories: {e}")
            return False
    
    def clear_job_files(self) -> bool:
        """
        Clear all local files associated with this job with user isolation.

        Returns:
            bool: True if files were cleared successfully
        """
        try:
            job_dir = f"tmp/{self.user_id}/recon/{self.job_record.id}"
            if os.path.exists(job_dir):
                import shutil
                shutil.rmtree(job_dir)
                logger.info(f"Cleared job files for job {self.job_record.id} (user: {self.user_id})")
            return True
        except Exception as e:
            logger.error(f"Failed to clear job files: {e}")
            return False
