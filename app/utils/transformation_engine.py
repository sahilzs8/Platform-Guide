"""
Simplified pandas-based transformation engine for basic type casting and column mapping.

This module processes transformation configuration to apply type casting and 
column renaming to pandas DataFrames based on schema configuration.
"""

from app.services.logging_service import get_logger
import pandas as pd
from datetime import datetime
from typing import Dict, Any, Union, List
from pathlib import Path
from .pandas_utils import DataFrameReader

logger = get_logger(__name__)


def transform_file_with_config(file_path: Union[str, Path], config: Dict[str, Any]) -> pd.DataFrame:
    """
    Simple function to read a file and apply transformations based on config.
    
    Args:
        file_path: Path to the file to read and transform
        config: Transformation configuration dictionary with columns
        
    Returns:
        Transformed pandas DataFrame
    """
    # Read the file
    df_reader = DataFrameReader()
    df = df_reader.read(file_path)
    logger.info(f"Read file: {file_path} with shape {df.shape}")
    
    # Apply transformations
    transformed_df = transform_dataframe_with_config(df, config)
    
    logger.info(f"Transformation completed. Final DataFrame shape: {transformed_df.shape}")
    logger.info(f"Final columns: {list(transformed_df.columns)}")
    
    return transformed_df


def transform_dataframe_with_config(df: pd.DataFrame, config: Dict[str, Any]) -> pd.DataFrame:
    """
    Apply transformations to a DataFrame based on config.
    This transforms the raw extracted CSV data into properly typed, clean data that the Recon Agent can work with for reconciliation
    
    Args:
        df: Input DataFrame
        config: Transformation configuration dictionary with columns
        
    Returns:
        Transformed pandas DataFrame
    """
    # Validate config
    if not isinstance(config, dict) or "columns" not in config:
        raise ValueError("Configuration must be a dictionary with 'columns' key")
    
    result_df = df.copy()
    
    logger.info(f"Starting transformation with {len(config.get('columns', []))} column configurations")
    logger.info(f"Input DataFrame has {len(df.columns)} columns: {list(df.columns)}")
    
    # Process each column configuration
    for column_config in config.get("columns", []):
        col_name = column_config["columnName"]
        target_name = column_config["targetName"]
        data_type = column_config["dataType"]
        date_formats = column_config.get("date_format", [])
        
        # Skip if source column doesn't exist
        if col_name not in result_df.columns:
            logger.warning(f"Source column '{col_name}' not found. Available columns: {list(result_df.columns)}")
            continue
        
        try:
            # Copy/rename column
            if col_name != target_name:
                result_df[target_name] = result_df[col_name]
            
            # Apply type casting
            result_df[target_name] = _cast_column(
                result_df[target_name], 
                data_type, 
                date_formats
            )
            
            logger.debug(f"Successfully processed column: {col_name} -> {target_name} ({data_type})")
            
        except Exception as e:
            logger.error(f"Error processing column '{col_name}' -> '{target_name}': {str(e)}")
            # Continue processing other columns
    
    # Select only the target columns in the specified order
    target_columns = []
    for col in config["columns"]:
        if col["targetName"] in result_df.columns:
            target_columns.append(col["targetName"])
    
    result_df = result_df[target_columns]
    
    logger.info(f"Transformation completed. Result DataFrame shape: {result_df.shape}")
    logger.info(f"Result columns: {list(result_df.columns)}")
    
    return result_df


def _clean_numeric_string(series: pd.Series) -> pd.Series:
    """
    Clean numeric strings by removing commas, whitespace, and other formatting.
    
    Args:
        series: pandas Series with potentially formatted numeric strings
        
    Returns:
        Cleaned pandas Series
    """
    if series.dtype == 'object':  # String or mixed type
        # Clean string values: remove commas, whitespace, and handle various formats
        cleaned = series.astype(str).str.replace(',', '').str.strip()
        return cleaned
    else:
        # Already numeric, return as is
        return series

def _cast_column(series: pd.Series, data_type: str, date_formats: List[str] = None) -> pd.Series:
    """
    Cast a pandas Series to the specified data type.
    
    Args:
        series: pandas Series to cast
        data_type: Target data type (string, integer, double, boolean, date, timestamp)
        date_formats: List of date formats to try for date/timestamp columns
        
    Returns:
        Casted pandas Series
    """
    try:
        if data_type.lower() == "string":
            return series.astype(str)
            
        elif data_type.lower() in ["integer", "int"]:
            # Clean numeric strings before conversion
            cleaned_series = _clean_numeric_string(series)
            return pd.to_numeric(cleaned_series, errors='coerce').astype('Int64')
            
        elif data_type.lower() in ["double", "float"]:
            # Clean numeric strings before conversion
            cleaned_series = _clean_numeric_string(series)
            return pd.to_numeric(cleaned_series, errors='coerce')
            
        elif data_type.lower() in ["boolean", "bool"]:
            # Handle various boolean representations
            return series.astype(str).str.lower().map({
                'true': True, 'false': False, 
                '1': True, '0': False,
                'yes': True, 'no': False,
                't': True, 'f': False
            }).fillna(False).astype(bool)
            
        elif data_type.lower() == "date":
            return _parse_dates(series, date_formats, return_date=True)
            
        elif data_type.lower() == "timestamp":
            return _parse_dates(series, date_formats, return_date=False)
            
        else:
            logger.warning(f"Unknown data type: {data_type}, keeping as string")
            return series.astype(str)
            
    except Exception as e:
        logger.error(f"Error casting to {data_type}: {str(e)}")
        return series


def _parse_dates(series: pd.Series, date_formats: List[str] = None, return_date: bool = False) -> pd.Series:
    """
    Parse dates/timestamps with multiple format support.
    
    Args:
        series: pandas Series with date/timestamp strings
        date_formats: List of date formats to try
        return_date: If True, return date only; if False, return timestamp
        
    Returns:
        pandas Series with parsed dates/timestamps
    """
    if not date_formats:
        # Default parsing
        parsed = pd.to_datetime(series, errors='coerce')
        return parsed.dt.date if return_date else parsed
    
    result = pd.Series([None] * len(series), index=series.index)
    
    # Convert PySpark formats to pandas formats
    pandas_formats = [_convert_spark_to_pandas_format(fmt) for fmt in date_formats]
    
    for fmt in pandas_formats:
        if fmt == "unix_timestamp":
            # Handle unix timestamp
            mask = result.isna()
            if mask.any():
                try:
                    parsed = pd.to_datetime(series[mask], unit='s', errors='coerce')
                    result.loc[mask] = parsed.dt.date if return_date else parsed
                except:
                    continue
        else:
            # Handle regular date formats
            mask = result.isna()
            if mask.any():
                try:
                    parsed = pd.to_datetime(series[mask], format=fmt, errors='coerce')
                    if return_date:
                        result.loc[mask] = parsed.dt.date
                    else:
                        result.loc[mask] = parsed
                except:
                    continue
    
    # Final fallback to pandas default parsing
    mask = result.isna()
    if mask.any():
        try:
            parsed = pd.to_datetime(series[mask], errors='coerce')
            if return_date:
                result.loc[mask] = parsed.dt.date
            else:
                result.loc[mask] = parsed
        except:
            pass
    
    return result


def _convert_spark_to_pandas_format(spark_format: str) -> str:
    """
    Convert Spark/PySpark date format to pandas strftime format.
    
    Args:
        spark_format: Spark date format string
        
    Returns:
        pandas strftime format string
    """
    if spark_format == "unix_timestamp":
        return "unix_timestamp"
    
    # Common format mappings
    format_mapping = {
        'YYYY': '%Y',
        'yyyy': '%Y',
        'YY': '%y',
        'yy': '%y',
        'MM': '%m',
        'MMM': '%b',
        'MMMM': '%B',
        'DD': '%d',
        'dd': '%d',
        'D': '%d',
        'd': '%d',
        'HH': '%H',
        'hh': '%I',
        'MM': '%M',  # Minutes
        'mm': '%M',  # Minutes
        'SS': '%S',
        'ss': '%S',
        'microseconds': '%f',
        'AM': '%p',
        'PM': '%p'
    }
    
    pandas_format = spark_format
    
    # Apply mappings in order of specificity (longer patterns first)
    sorted_mappings = sorted(format_mapping.items(), key=lambda x: len(x[0]), reverse=True)
    for spark_fmt, pandas_fmt in sorted_mappings:
        pandas_format = pandas_format.replace(spark_fmt, pandas_fmt)
    
    # Handle special cases
    pandas_format = pandas_format.replace('_', '-')  # YYYY_MM_DD -> YYYY-MM-DD
    pandas_format = pandas_format.replace(' UTC', '')  # Remove UTC suffix
    
    return pandas_format


class TransformationEngine:
    """
    Simplified transformation engine for basic type casting and column mapping.
    
    This class processes transformation configurations focusing on:
    1. Column type casting (string, integer, double, boolean, date, timestamp)
    2. Column renaming (columnName -> targetName)
    3. Date/timestamp parsing with multiple format support
    """
    
    def __init__(self, config: Dict[str, Any]):
        """
        Initialize the transformation engine with a configuration.
        
        Args:
            config: The transformation configuration dictionary with columns
        """
        self.config = config
        self.df_reader = DataFrameReader()
        self._validate_config()
        logger.info(f"Initialized transformation engine with {len(self.config.get('columns', []))} column configurations")
    
    def _validate_config(self):
        """Validate the configuration structure."""
        if not isinstance(self.config, dict):
            raise ValueError("Configuration must be a dictionary")
        
        if "columns" not in self.config:
            raise ValueError("Configuration must contain a 'columns' key")
        
        if not isinstance(self.config["columns"], list):
            raise ValueError("'columns' must be a list")
        
        for idx, column_config in enumerate(self.config["columns"]):
            if not isinstance(column_config, dict):
                raise ValueError(f"Column config at index {idx} must be a dictionary")
            
            required_keys = ["columnName", "dataType", "targetName"]
            for key in required_keys:
                if key not in column_config:
                    raise ValueError(f"Column config at index {idx} missing required key: {key}")
    
    def transform_file(self, file_path: Union[str, Path]) -> pd.DataFrame:
        """
        Read a file and apply transformations.
        
        Args:
            file_path: Path to the file to read and transform
            
        Returns:
            Transformed pandas DataFrame
        """
        # Read the file
        df = self._read_file(file_path)
        
        # Apply transformations
        return self.transform(df)
    
    def _read_file(self, file_path: Union[str, Path]) -> pd.DataFrame:
        """
        Read a file into a pandas DataFrame using DataFrameReader.
        
        Args:
            file_path: Path to the file
            
        Returns:
            pandas DataFrame
        """
        try:
            df = self.df_reader.read(file_path)
            logger.info(f"Read file: {file_path} with shape {df.shape}")
            return df
        except Exception as e:
            logger.error(f"Error reading file {file_path}: {str(e)}")
            raise
    
    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Apply all transformations defined in the configuration to the DataFrame.
        
        Args:
            df: Input DataFrame
            
        Returns:
            Transformed DataFrame with type casting and column mapping applied
        """
        return transform_dataframe_with_config(df, self.config)


def transform_data(file_path: Union[str, Path], config: Dict[str, Any]) -> pd.DataFrame:
    """
    Convenience function to transform data from a file using a configuration.
    
    Args:
        file_path: Path to the file to read and transform
        config: Transformation configuration
        
    Returns:
        Transformed pandas DataFrame
    """
    return transform_file_with_config(file_path, config)

