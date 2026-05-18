from typing import Dict, Any, Optional, List, Union
from pathlib import Path
from app.etl_engine.workflow_engine.step_executors.base_executor import BaseStepExecutor
from app.etl_engine.reconciliation_engine import run_reconciliation_with_sql
from app.services.logging_service import get_logger
import duckdb

logger = get_logger(__name__)

class SQLStepExecutor(BaseStepExecutor):
    """
    Executor for SQL workflow steps.
    """
    
    async def execute(self, step_id: str, step_name: str, step_spec: Dict[str, Any], inputs: Dict[str, Union[str, List[str]]]) -> Optional[str]:
        """
        Execute SQL step using embedded config_data.

        Inputs can be:
        - Single file: {"orders": "/path/to/orders.csv"}
        - Multi-file: {"recon_files": ["/path/to/file1.csv", "/path/to/file2.csv"]}

        step_spec expected formats:
        1. With embedded config: {"config_id": "uuid", "config_data": {"sql_query": "..."}}
        2. Inline query: {"query": "SELECT..."}
        """
        logger.info(f"Executing SQL step: {step_name} ({step_id})")

        result_df = None
        sql_query = None

        # Option 1: Check for embedded config_data (from snapshotted config)
        config_data = step_spec.get("config_data")
        if config_data:
            sql_query = config_data.get("sql_query") or config_data.get("query")
            if not sql_query:
                raise ValueError(
                    f"SQL step {step_name} has config_data but no sql_query/query field"
                )

        # Option 2: Check for inline query (backward compatible)
        if not sql_query:
            sql_query = step_spec.get("query")

        # Validation
        if not sql_query:
            raise ValueError(
                f"SQL step {step_name} requires either:\n"
                f"  1. Embedded config: {{'config_data': {{'sql_query': '...'}}}}\n"
                f"  2. Inline query: {{'query': 'SELECT...'}}"
            )

        # Normalize inputs - pass through as-is (no concatenation)
        normalized_inputs = self.normalize_inputs(step_id, inputs)

        # Load all input files into DataFrames and register as tables
        table_df_map = {}
        for input_label, file_path in normalized_inputs.items():
            if isinstance(file_path, list):
                # Multi-file input: register each file as separate table
                for idx, path in enumerate(file_path):
                    table_name = self._derive_table_name(input_label, path, idx)
                    logger.info(f"Loading '{table_name}' from {path}")
                    table_df_map[table_name] = self.load_df(path)
            else:
                # Single-file input: use input label as table name
                logger.info(f"Loading '{input_label}' from {file_path}")
                table_df_map[input_label] = self.load_df(file_path)

        # Run SQL execution with DuckDB
        logger.info(f"Running SQL query on {len(table_df_map)} tables: {list(table_df_map.keys())}")
        try:
            # Create DuckDB connection and execute SQL directly
            conn = duckdb.connect()
            try:
                # Log the SQL query for debugging
                logger.info("Executing SQL Query:")
                logger.info(sql_query)
                logger.info("DataFrames registered as tables:")
                for table_name, df in table_df_map.items():
                    logger.info(f"  {table_name}: {df.shape}")

                # Register DataFrames as tables
                for table_name, df in table_df_map.items():
                    conn.register(table_name, df)

                # Execute the SQL query directly
                result_df = conn.execute(sql_query).fetchdf()
                logger.info(f"Query result shape: {result_df.shape}")
                logger.info(result_df.head())
            finally:
                conn.close()

        except Exception as e:
            logger.error(f"Error executing SQL query: {e}")
            raise

        # Save result
        if result_df is not None:
            output_path = self.generate_output_path(step_id)
            self.save_df(result_df, output_path)
            logger.info(f"SQL step completed. Output saved to: {output_path}")
            return output_path
        else:
            logger.info(f"SQL step {step_name} completed. No output generated.")
            return None

    def _derive_table_name(self, input_label: str, file_path: str, index: int) -> str:
        """
        Derive table name for multi-file inputs.

        Strategy: Use filename without extension for better SQL readability.
        Example: "/path/to/orders.csv" -> "orders"
        Example: "/path/to/customers.csv" -> "customers"

        If filename is not SQL-safe, sanitize it.

        Args:
            input_label: The input binding label
            file_path: Path to the file
            index: Index in the multi-file array

        Returns:
            SQL-safe table name
        """
        # Extract filename without extension
        filename = Path(file_path).stem

        # Sanitize for SQL (remove special chars, ensure starts with letter)
        # Replace hyphens and spaces with underscores
        sanitized = filename.replace("-", "_").replace(" ", "_").replace(".", "_")

        # Remove any other non-alphanumeric characters
        sanitized = "".join(c for c in sanitized if c.isalnum() or c == "_")

        # Ensure it starts with a letter (SQL requirement)
        if not sanitized or not sanitized[0].isalpha():
            sanitized = f"table_{sanitized}" if sanitized else f"table_{index}"

        return sanitized
