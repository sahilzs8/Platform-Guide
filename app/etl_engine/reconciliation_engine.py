"""
Reconciliation Engine Module

This module contains functions for running reconciliation operations using direct SQL execution.
"""

from app.services.logging_service import get_logger
import pandas as pd
import duckdb

# Configure logging
logger = get_logger(__name__)


def run_reconciliation_with_sql(table_df_map: dict, sql_query: str) -> pd.DataFrame:
    """
    Run reconciliation using direct SQL execution.
    
    Args:
        table_df_map: Dictionary containing table names as keys and DataFrames as values
        sql_query: SQL query string for reconciliation
        
    Returns:
        pd.DataFrame: Reconciliation results
    """
    try:
        # Create DuckDB connection and execute SQL directly
        conn = duckdb.connect()
        try:
            # Log the SQL query for debugging
            logger.info("Executing SQL Query:")
            logger.info(sql_query)
            print("Data size for reconciliation:")
            for table_name, df in table_df_map.items():
                print(f"{table_name}: {df.shape}")

            # Register DataFrames as tables
            for table_name, df in table_df_map.items():
                conn.register(table_name, df)
            
            print("Executing recon query with direct SQL:")
            # Execute the SQL query directly
            result_df = conn.execute(sql_query).fetchdf()
            print("Completed executing recon query with direct SQL:")
            
            print(result_df.head())
            return result_df
            
        finally:
            conn.close()
            
    except Exception as e:
        logger.error(f"Error in run_reconciliation_with_sql: {e}")
        raise


# Keep legacy function for backward compatibility
def run_reconciliation_with_json_engine(table_df_map: dict, json_sql_query) -> pd.DataFrame:
    """
    Legacy function for backward compatibility.
    This function is deprecated and should not be used for new implementations.
    """
    logger.warning("Using deprecated run_reconciliation_with_json_engine function. Please use run_reconciliation_with_sql instead.")
    # This would need to be implemented if backward compatibility is required
    raise NotImplementedError("Legacy JSON engine function is deprecated. Use run_reconciliation_with_sql instead.") 