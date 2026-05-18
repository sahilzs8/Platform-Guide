# recon_engine/engine.py

import pandas as pd
import os
import logging
from app.services.logging_service import get_logger
from datetime import datetime
from app.etl_engine import run_reconciliation_with_sql

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = get_logger(__name__)

def run_reconciliation(config: dict, sql_query: str) -> pd.DataFrame:
    """
    Perform reconciliation between two dataframes based on configuration,
    add a 'recon_status' column, save the result to specified directory as CSV,
    and return the dataframe with standardized column names.

    Parameters
    ----------
    config : dict
        {
            "df1": <pd.DataFrame>,
            "df2": <pd.DataFrame>,
            "output_filename": "<optional - str>",
            "output_directory": "<optional - str, defaults to 'tmp'>"
        }
    sql_query : str
        SQL query string for reconciliation

    Returns
    -------
    pd.DataFrame
        DataFrame with reconciliation results and standardized column names
    """
    try:
        # Extract SQL query from config (if not passed directly)
        if not sql_query:
            sql_query = config.get("sql_query")
            if not sql_query:
                raise ValueError("No SQL query found in configuration")

        result_df = run_reconciliation_with_sql(config, sql_query)
        logger.info(f"SQL reconciliation completed. Result: {len(result_df)} rows")
        
        # Post-process to add reconciliation status and standardize column names
        result_df = _post_process_reconciliation_result(result_df)
        
        # Save results
        _save_reconciliation_result(result_df, config)
        
        return result_df
        
    except Exception as e:
        logger.error(f"Error in run_reconciliation: {e}")
        raise

def _post_process_reconciliation_result(result_df: pd.DataFrame) -> pd.DataFrame:
    """
    Post-process the JSON engine result to add reconciliation status and standardize column names.
    """
    # Map JSON engine result columns to standardized column names
    column_mapping = {}
    

    #TODO: Use configuration and find the amount and join keys or modify prompt to give standard name
    # Find amount columns by pattern matching
    amount_columns = [col for col in result_df.columns if 'amount' in col.lower() or 'total' in col.lower()]
    if len(amount_columns) >= 2:
        column_mapping['sys_a_amount'] = amount_columns[0]
        column_mapping['sys_b_amount'] = amount_columns[1]
    elif len(amount_columns) == 1:
        column_mapping['sys_a_amount'] = amount_columns[0]
        column_mapping['sys_b_amount'] = None
    
    # Try to identify join key column - look for common patterns
    #
    # Do not treat standardized output columns as join keys — SQL often emits
    # sys_a_txn_ref_id / sys_b_txn_ref_id alongside a real key (e.g. reconciliation_key).
    # Including them here makes join_key_columns[1] == sys_a_txn_ref_id and prevents
    # filling sys_b_txn_ref_id because the loop skips columns already present in result_df.
    _txn_ref_output_cols = {'sys_a_txn_ref_id', 'sys_b_txn_ref_id'}
    join_key_columns = [
        col for col in result_df.columns
        if any(keyword in col.lower() for keyword in ['_id', '_key'])
        and col not in _txn_ref_output_cols
    ]
    if join_key_columns:
        column_mapping['sys_a_txn_ref_id'] = join_key_columns[0]
        # If we don't have an obvious second key column, use the same key for sys_b_txn_ref_id
        column_mapping['sys_b_txn_ref_id'] = join_key_columns[1] if len(join_key_columns) > 1 else join_key_columns[0]
    else:
        # Use the first column as join key if no obvious candidate
        fallback_key = result_df.columns[0] if len(result_df.columns) > 0 else None
        column_mapping['sys_a_txn_ref_id'] = fallback_key
        column_mapping['sys_b_txn_ref_id'] = fallback_key

    # Try to identify date columns
    date_columns = [col for col in result_df.columns if 'date' in col.lower() or 'time' in col.lower()]
    if len(date_columns) >= 2:
        column_mapping['sys_a_date'] = date_columns[0]
        column_mapping['sys_b_date'] = date_columns[1]
    elif len(date_columns) == 1:
        column_mapping['sys_a_date'] = date_columns[0]
        column_mapping['sys_b_date'] = None
    
    # Create a new DataFrame with standardized column names
    standardized_df = pd.DataFrame()
    

    
    # # Add reconciliation status with improved logic
    # def get_recon_status(row):
    #     # Check if we have a valid transaction reference
    #     has_txn_ref = not pd.isnull(row.get('txn_ref_id', None))
        
    #     # Get amounts, treating nulls as 0 for comparison
    #     amount1 = 0 if pd.isnull(row.get('sys_a_amount', None)) else (row['sys_a_amount'])
    #     amount2 = 0 if pd.isnull(row.get('sys_b_amount', None)) else (row['sys_b_amount'])
        
    #     # Check if records exist in each system
    #     has_sys_a = not pd.isnull(row.get('sys_a_amount', None))
    #     has_sys_b = not pd.isnull(row.get('sys_b_amount', None))
        
    #     if not has_txn_ref:
    #         return 'Not Found-SysA'
    #     elif has_sys_a and not has_sys_b:
    #         return 'Not Found-SysB'
    #     elif has_sys_b and not has_sys_a:
    #         return 'Not Found-SysA'
    #     elif has_sys_a and has_sys_b:
    #         # Both systems have data, check if amounts match
    #         if abs(amount1 - amount2) <= 1:  # Use small tolerance for floating point
    #             return 'Matched'
    #         else:
    #             return 'Not Matched'
    #     else:
    #         # Neither system has data
    #         return 'Not Found-SysA'

    # standardized_df['recon_status'] = standardized_df.apply(get_recon_status, axis=1)
    
    # Add original columns that weren't mapped
    for col in result_df.columns:
        standardized_df[col] = result_df[col]
    # ===== STATUS PASS-THROUGH (do NOT normalize) =====

    # Preserve detailed status for UI/debugging and future extensibility
    standardized_df['recon_status_detail'] = standardized_df['recon_status'].copy()

    # Pass through statuses as-is - no normalization to legacy "Matched"/"Not Matched"

    def get_remark(status):
        if status == 'Matched (Perfect)':
            return 'Records found in both systems with matching amounts (within tolerance)'
        elif status == 'Matched (with Variance)':
            return 'Records found in both systems with amount variance beyond tolerance'
        elif status == 'Not Found-Table1':
            return 'Record exists in table2 but not found in table1'
        elif status == 'Not Found-Table2':
            return 'Record exists in table1 but not found in table2'
        else:
            return 'Unknown reconciliation status'
    
    standardized_df['remark'] = standardized_df['recon_status'].apply(get_remark)

    for std_col, source_col in column_mapping.items():
        if not std_col:
            continue

        # If the standardized column already exists in the engine output, preserve it.
        if std_col in result_df.columns:
            continue

        if source_col and source_col in result_df.columns:
            standardized_df[std_col] = result_df[source_col]
        else:
            # Only set to None if it doesn't exist yet; don't clobber any existing data.
            if std_col not in standardized_df.columns:
                standardized_df[std_col] = None

    def _series_is_blank(s: pd.Series) -> pd.Series:
        if s.dtype == object:
            str_s = s.astype(str).str.strip()
            return s.isna() | str_s.isin(['', 'nan', 'None', '<NA>'])
        return s.isna()

    # Align standardized sys_* fields with recon_status when SQL used a coalesced row key
    # (same value on both sides). Do not copy from reconcile_key — B-only / A-only rows must
    # not show the missing side's identifiers or amounts in sys_* columns.
    if 'recon_status' in standardized_df.columns:
        only_b = standardized_df['recon_status'] == 'Not Found-Table1'
        only_a = standardized_df['recon_status'] == 'Not Found-Table2'
        for col in ('sys_a_txn_ref_id', 'sys_a_amount'):
            if col in standardized_df.columns and only_b.any():
                standardized_df.loc[only_b, col] = pd.NA
        for col in ('sys_b_txn_ref_id', 'sys_b_amount'):
            if col in standardized_df.columns and only_a.any():
                standardized_df.loc[only_a, col] = pd.NA

    # Matched rows only: if SQL left sys_b_txn_ref_id blank but sys_a has the shared key, copy once.
    # No join-key / reconcile_key backfill — other cases rely on SQL SELECTs.
    if (
        'sys_b_txn_ref_id' in standardized_df.columns
        and 'recon_status' in standardized_df.columns
        and 'sys_a_txn_ref_id' in standardized_df.columns
    ):
        matched = standardized_df['recon_status'].isin(
            ['Matched (Perfect)', 'Matched (with Variance)']
        )
        blank_b = _series_is_blank(standardized_df['sys_b_txn_ref_id'])
        has_sa = ~_series_is_blank(standardized_df['sys_a_txn_ref_id'])
        m = matched & blank_b & has_sa
        if m.any():
            standardized_df.loc[m, 'sys_b_txn_ref_id'] = standardized_df.loc[m, 'sys_a_txn_ref_id']

    
    # Log reconciliation statistics
    status_counts = standardized_df['recon_status'].value_counts()
    logger.info(f"Reconciliation statistics: {status_counts.to_dict()}")
    
    return standardized_df

def _save_reconciliation_result(output_df: pd.DataFrame, config: dict) -> None:
    """
    Save reconciliation result to CSV file.
    """
    logger.info("Saving reconciliation result to CSV")
    
    # Get output directory from config or use default
    output_dir = config.get("output_directory", "tmp")
    os.makedirs(output_dir, exist_ok=True)

    # Generate default filename if not provided
    output_filename = config.get("output_filename")
    if not output_filename:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_filename = f"reconciliation_result_{timestamp}.csv"

    # Full path
    output_path = os.path.join(output_dir, output_filename)

    # Save as CSV
    output_df.to_csv(output_path, index=False)

    logger.info(f"Reconciliation result saved to: {output_path}")
    logger.info(f"Output columns: {list(output_df.columns)}")

if __name__ == "__main__":
    # Example 1: Direct dataframe input (original approach)
    print("=== Example 1: Direct Dataframe Input ===")
    config_direct = {
        "df1": pd.read_csv("/Users/saiyajin/Documents/Pinelabs/RedGiraffe/redgirraffe_wohoo_outstanding_data.csv"),
        "df2": pd.read_csv("/Users/saiyajin/Documents/Pinelabs/RedGiraffe/red giraffe settlement.csv"),
        "join_columns": {"df1_column": "ref_no", "df2_column": "common_order_id"},
        "amount_columns": {"df1_amount_column": "cardloadamount", "df2_amount_column": "settlement_amount"},
        "date_columns": {"df1_date_column": "transaction_date", "df2_date_column": "settlement_date"},  # Optional
        "json_sql_query": {
            "type": "select",
            "columns": [
                {"expression": {"column": "ref_no"}, "alias": "txn_ref_id", "data_type": "TEXT"},
                {"expression": {"column": "cardloadamount"}, "alias": "sys_a_amount", "data_type": "NUMERIC"},
                {"expression": {"column": "settlement_amount"}, "alias": "sys_b_amount", "data_type": "NUMERIC"},
                {"expression": {"column": "transaction_date"}, "alias": "sys_a_date", "data_type": "DATE"},
                {"expression": {"column": "settlement_date"}, "alias": "sys_b_date", "data_type": "DATE"}
            ],
            "from": {"table": "table1"},
            "joins": [
                {
                    "type": "full",
                    "table": "table2",
                    "on": {
                        "boolean_op": {
                            "operator": "=",
                            "left": {"column": "ref_no"},
                            "right": {"column": "common_order_id"}
                        }
                    }
                }
            ]
        },
        "output_directory": "/Users/saiyajin/Documents/GitHub/zen-ai-hub/app/tmp",
        "output_filename": "reconciliation_result_direct.csv"
    }
    # run_reconciliation(config_direct)
    
    # Example 2: File configuration with file reader (new approach)
    print("\n=== Example 2: File Configuration with File Reader ===")
    config_file_reader = {
        "df1_config": {
            "file_path": "/Users/saiyajin/Documents/Pinelabs/RedGiraffe/redgirraffe_wohoo_outstanding_data.csv",
            "header_config": {
                "header_row_index": 0,  # Assuming header is at row 0
                "headers_columns": [
                    "ref_no", "cardloadamount", "other_columns..."  # Add actual column names
                ],
                "repeated_headers": {
                    "has_repeated_headers": False,
                    "repeated_header_indices": []
                }
            }
        },
        "df2_config": {
            "file_path": "/Users/saiyajin/Documents/Pinelabs/RedGiraffe/red giraffe settlement.csv",
            "header_config": {
                "header_row_index": 0,  # Assuming header is at row 0
                "headers_columns": [
                    "common_order_id", "settlement_amount", "other_columns..."  # Add actual column names
                ],
                "repeated_headers": {
                    "has_repeated_headers": False,
                    "repeated_header_indices": []
                }
            }
        },
        "join_columns": {"df1_column": "ref_no", "df2_column": "common_order_id"},
        "amount_columns": {"df1_amount_column": "cardloadamount", "df2_amount_column": "settlement_amount"},
        "date_columns": {"df1_date_column": "transaction_date", "df2_date_column": "settlement_date"},  # Optional
        "json_sql_query": {
            "type": "select",
            "columns": [
                {"expression": {"column": "ref_no"}, "alias": "txn_ref_id", "data_type": "TEXT"},
                {"expression": {"column": "cardloadamount"}, "alias": "sys_a_amount", "data_type": "NUMERIC"},
                {"expression": {"column": "settlement_amount"}, "alias": "sys_b_amount", "data_type": "NUMERIC"},
                {"expression": {"column": "transaction_date"}, "alias": "sys_a_date", "data_type": "DATE"},
                {"expression": {"column": "settlement_date"}, "alias": "sys_b_date", "data_type": "DATE"}
            ],
            "from": {"table": "table1"},
            "joins": [
                {
                    "type": "full",
                    "table": "table2",
                    "on": {
                        "boolean_op": {
                            "operator": "=",
                            "left": {"column": "ref_no"},
                            "right": {"column": "common_order_id"}
                        }
                    }
                }
            ]
        },
        "output_directory": "/Users/saiyajin/Documents/GitHub/zen-ai-hub/app/tmp",
        "output_filename": "reconciliation_result_file_reader.csv"
    }
    
    # Uncomment to test file reader approach
    # run_reconciliation(config_file_reader)
    
    
    # Reading 
    # Schema Detection 
    # Transformation 
    # Recon Identification 
    # Recon Solution

    
    # Use the Config table and get the data from the source and run the recon