from typing import Dict, Any, Optional, List, Union
import os
import pandas as pd
import duckdb

from app.etl_engine.workflow_engine.step_executors.base_executor import BaseStepExecutor
from app.services.logging_service import get_logger

# Omnizen Transformation Utilities
from app.etl_engine.file_table_extractor import FileTableExtractor
from app.utils.transformation_engine import transform_dataframe_with_config
from app.transformer import transform_df_sqlcompatible
from app.schemas.json_query import SQLCompatibleQuery

logger = get_logger(__name__)

class ConfigStepExecutor(BaseStepExecutor):
    """
    Executor for configuration-based workflow steps.
    Supports extraction, schema transformation, and SQL/JSON based derived columns.
    """
    def _apply_transformations(self, df: pd.DataFrame, transformation_config: Dict[str, Any]) -> pd.DataFrame:
        """
        Apply transformations using either derived columns (pure SQL) or legacy SQLCompatibleQuery format.
        
        Args:
            df: Input dataframe
            transformation_config: Transformation configuration
            
            
        Returns:
            pd.DataFrame: Transformed dataframe
        """
        if not transformation_config:
            return df
        
        
        try:
            # Check if this is the new format with derived_columns (pure SQL queries)
            if "derived_columns" in transformation_config and isinstance(transformation_config.get("derived_columns"), list):
                # New format: Apply derived columns using pure SQL queries
                derived_columns = transformation_config["derived_columns"]
        
                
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
                        finally:
                            conn.close()
                    except Exception as e:
                        logger.error(f"Error applying derived column '{column_name}': {str(e)}")
                        raise ValueError(f"Failed to apply derived column '{column_name}': {str(e)}")
                
                return df
            else:
                # Legacy format: Use SQLCompatibleQuery (for backward compatibility)
                json_query = SQLCompatibleQuery(**(transformation_config))
                transformed_df = transform_df_sqlcompatible(df, json_query)

                if transformed_df is None:
                    raise ValueError(f"Transformation failed for config: {transformation_config}")
                for col in transformed_df:
                    df[col] = transformed_df[col]
                
                return df
            
        except Exception as e:
            logger.error(f"Error applying transformations: {str(e)}")
            raise
    

    async def execute(self, step_id: str, step_name: str, step_spec, inputs: Dict[str, Union[str, List[str]]]) -> Optional[str]:
        """
        Execute config step using embedded config_data from step_spec.

        Config steps only support single-file inputs. Multi-file inputs will be rejected.

        step_spec expected format:
        {
            "config_id": "uuid",        # For traceability (optional)
            "config_type": "schema_config",  # Type of config (required)
            "config_data": {...}        # Actual configuration (required)
        }
        """
        logger.info(f"Executing config step: {step_name} ({step_id})")

        # Extract config_data and config_type from step_spec
        config_data = step_spec.get("config_data")
        config_type = step_spec.get("config_type")

        if not config_data:
            raise ValueError(
                f"Config step {step_name} missing 'config_data' in step_spec. "
                f"step_spec should contain embedded config_data, not just config_id."
            )

        if not config_type:
            raise ValueError(
                f"Config step {step_name} missing 'config_type' in step_spec."
            )

        # Get input file path
        if not inputs:
            raise ValueError(f"Config step {step_name} requires at least one input file")

        # Get first input - config steps only support single file
        input_label, file_path = next(iter(inputs.items()))

        # Validate: Config steps do not support multi-file inputs
        if isinstance(file_path, list):
            raise ValueError(
                f"Config step '{step_name}' does not support multi-file inputs. "
                f"Input '{input_label}' has {len(file_path)} files. "
                f"Config operations (header detection, schema mapping, transformations) "
                f"require a single input file. "
                f"To process multiple files, use SQL steps to union/join them first."
            )

        # Call the existing execute_config method with single file
        return await self.execute_config(step_id, step_name, config_type, config_data, file_path)


    async def execute_config(self, step_id: str, step_name:str, config_type: str,config_data,input_file_path: str) -> Optional[str]:
        
        # Load inputs
        if not input_file_path:
                raise ValueError(f"Extraction step {step_name} requires at least one input file")
        
        input_df = self.load_df(input_file_path)
            
        result_df: Optional[pd.DataFrame] = None
        
        # 1. Detection: Extraction Configuration
        if config_type == "file_read_config":
            logger.info(f"Detected Extraction Config for step {step_name}")
            # Extraction needs a file path, but we might have multiple and the config only supports one file_path.
            # Usually extraction is a root step.

            # Extract the actual file read configuration from the wrapper structure
            # The stored config has structure: {feedback, explanation, file_read_configuration: {table_data: [...]}}
            # FileTableExtractor expects: {table_data: [...]}
            extraction_config = config_data.get('file_read_configuration', config_data) if isinstance(config_data, dict) else config_data

            # Debug: Log config_data structure
            logger.info(f"Config data keys: {list(config_data.keys()) if isinstance(config_data, dict) else 'NOT A DICT'}")
            table_data = extraction_config.get("table_data", []) if isinstance(extraction_config, dict) else []
            logger.info(f"Table data count: {len(table_data)}, table names: {[t.get('name') for t in table_data] if table_data else 'EMPTY'}")
            logger.info(f"Input file path: {input_file_path}")

            extractor = FileTableExtractor(
                file_path=input_file_path,
                config=extraction_config
            )
            extracted_tables = extractor.extract_all_tables()
            if not extracted_tables:
                raise ValueError(f"No tables extracted in step {step_name}")
            
            # Use the first table found
            result_df = pd.DataFrame(list(extracted_tables.values())[0])
            
        # 2. Detection: Schema Configuration

        elif config_type == "schema_config":
            logger.info(f"Detected Schema Config for step {step_name}")

            # Extract the actual transformation config from the wrapper structure
            # The stored config has: {transformation_config: {columns: [...]}, explanation, question_to_user}
            # transform_dataframe_with_config expects: {columns: [...]}
            transformation_config = config_data.get('transformation_config', config_data) if isinstance(config_data, dict) else config_data

            logger.info(f"Schema config data keys: {list(config_data.keys()) if isinstance(config_data, dict) else 'NOT A DICT'}")

            # Simple schema application (usually on a single table)
            result_df = transform_dataframe_with_config(input_df, transformation_config)
            
        # 3. Detection: SQL-based Transformation (Derived Columns)
        elif config_type == "transformation_config": 
        
            
            result_df = self._apply_transformations(input_df, config_data)
    
        if result_df is None:
            logger.error(f"Step {step_name} failed to produce an output")
            return None
            
        # Save result
        output_path = self.generate_output_path(step_id)
        self.save_df(result_df, output_path)
        
        logger.info(f"Config step completed. Output saved to: {output_path}")
        return output_path


