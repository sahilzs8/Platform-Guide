"""
Pandas utilities for reading and processing data files.
"""
import pandas as pd
from pathlib import Path
from typing import Union, Dict, Any
from app.services.logging_service import get_logger

logger = get_logger(__name__)


class DataFrameReader:
    """
    A utility class for reading and processing CSV and Parquet files into pandas DataFrames.
    """
    
    def __init__(self, default_encoding: str = 'utf-8-sig'):
        """
        Initialize the DataFrameReader.
        
        Args:
            default_encoding: Default encoding for CSV files
        """
        self.default_encoding = default_encoding
        self.supported_extensions = {'.csv', '.parquet'}
    
    def read(self, file_path: Union[str, Path], **kwargs) -> pd.DataFrame:
        """
        Read a CSV or Parquet file into a pandas DataFrame.
        
        Args:
            file_path: Path to the file (CSV or Parquet)
            **kwargs: Additional arguments to pass to pd.read_csv() or pd.read_parquet()
        
        Returns:
            pd.DataFrame: Loaded DataFrame
            
        Raises:
            ValueError: If file extension is not supported
            FileNotFoundError: If file doesn't exist
        """
        file_path = Path(file_path)
        
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")
        
        file_extension = file_path.suffix.lower()
        
        if file_extension not in self.supported_extensions:
            raise ValueError(
                f"Unsupported file extension: {file_extension}. "
                f"Supported: {', '.join(self.supported_extensions)}"
            )
        
        try:
            if file_extension == '.csv':
                return self._read_csv(file_path, **kwargs)
            elif file_extension == '.parquet':
                return self._read_parquet(file_path, **kwargs)
        
        except Exception as e:
            logger.error(f"Error reading file {file_path}: {str(e)}")
            raise
    
    def read_csv(self, file_path: Union[str, Path], **kwargs) -> pd.DataFrame:
        """
        Read a CSV file into a pandas DataFrame.
        
        Args:
            file_path: Path to the CSV file
            **kwargs: Additional arguments to pass to pd.read_csv()
        
        Returns:
            pd.DataFrame: Loaded DataFrame
        """
        file_path = Path(file_path)
        if file_path.suffix.lower() != '.csv':
            raise ValueError(f"File {file_path} is not a CSV file")
        
        return self._read_csv(file_path, **kwargs)
    
    def read_parquet(self, file_path: Union[str, Path], **kwargs) -> pd.DataFrame:
        """
        Read a Parquet file into a pandas DataFrame.
        
        Args:
            file_path: Path to the Parquet file
            **kwargs: Additional arguments to pass to pd.read_parquet()
        
        Returns:
            pd.DataFrame: Loaded DataFrame
        """
        file_path = Path(file_path)
        if file_path.suffix.lower() != '.parquet':
            raise ValueError(f"File {file_path} is not a Parquet file")
        
        return self._read_parquet(file_path, **kwargs)
    
    def _read_csv(self, file_path: Path, **kwargs) -> pd.DataFrame:
        """Internal method to read CSV files."""
        # Set default encoding if not provided
        if 'encoding' not in kwargs:
            kwargs['encoding'] = self.default_encoding
        
        logger.info(f"Reading CSV file: {file_path}")
        return pd.read_csv(file_path, **kwargs)
    
    def _read_parquet(self, file_path: Path, **kwargs) -> pd.DataFrame:
        """Internal method to read Parquet files."""
        logger.info(f"Reading Parquet file: {file_path}")
        return pd.read_parquet(file_path, **kwargs)
    
    def save(self, df: pd.DataFrame, file_path: Union[str, Path], **kwargs) -> None:
        """
        Save a pandas DataFrame to CSV or Parquet format.
        
        Args:
            df: DataFrame to save
            file_path: Path where to save the file
            **kwargs: Additional arguments to pass to to_csv() or to_parquet()
        
        Raises:
            ValueError: If file extension is not supported
        """
        file_path = Path(file_path)
        file_extension = file_path.suffix.lower()
        
        if file_extension not in self.supported_extensions:
            raise ValueError(
                f"Unsupported file extension: {file_extension}. "
                f"Supported: {', '.join(self.supported_extensions)}"
            )
        
        try:
            if file_extension == '.csv':
                self._save_csv(df, file_path, **kwargs)
            elif file_extension == '.parquet':
                self._save_parquet(df, file_path, **kwargs)
            
            logger.info(f"DataFrame saved successfully to: {file_path}")
        
        except Exception as e:
            logger.error(f"Error saving DataFrame to {file_path}: {str(e)}")
            raise
    
    def _save_csv(self, df: pd.DataFrame, file_path: Path, **kwargs) -> None:
        """Internal method to save CSV files."""
        # Set default encoding if not provided
        if 'encoding' not in kwargs:
            kwargs['encoding'] = self.default_encoding
        
        df.to_csv(file_path, **kwargs)
    
    def _save_parquet(self, df: pd.DataFrame, file_path: Path, **kwargs) -> None:
        """Internal method to save Parquet files."""
        df.to_parquet(file_path, **kwargs)
    
    def get_info(self, df: pd.DataFrame) -> Dict[str, Any]:
        """
        Get comprehensive information about a DataFrame.
        
        Args:
            df: DataFrame to analyze
        
        Returns:
            dict: Dictionary containing DataFrame information
        """
        return {
            'shape': df.shape,
            'columns': list(df.columns),
            'dtypes': df.dtypes.to_dict(),
            'memory_usage': df.memory_usage(deep=True).sum(),
            'null_counts': df.isnull().sum().to_dict(),
            'sample_data': df.head(5).to_dict('records'),
            'column_info': self._get_column_info(df)
        }
    
    def _get_column_info(self, df: pd.DataFrame) -> Dict[str, Dict[str, Any]]:
        """Get detailed information about each column."""
        column_info = {}
        
        for col in df.columns:
            col_data = df[col]
            info = {
                'dtype': str(col_data.dtype),
                'null_count': col_data.isnull().sum(),
                'null_percentage': (col_data.isnull().sum() / len(col_data)) * 100,
                'unique_count': col_data.nunique(),
                'unique_percentage': (col_data.nunique() / len(col_data)) * 100
            }
            
            # Add sample values for non-numeric columns
            if col_data.dtype == 'object':
                info['sample_values'] = col_data.dropna().head(3).tolist()
            
            column_info[col] = info
        
        return column_info
    
    def validate_file(self, file_path: Union[str, Path]) -> bool:
        """
        Validate if a file can be read by this reader.
        
        Args:
            file_path: Path to the file
        
        Returns:
            bool: True if file is valid and readable
        """
        file_path = Path(file_path)
        
        if not file_path.exists():
            logger.warning(f"File does not exist: {file_path}")
            return False
        
        if file_path.suffix.lower() not in self.supported_extensions:
            logger.warning(f"Unsupported file extension: {file_path.suffix}")
            return False
        
        return True

    def _get_column_metadata(self, df: pd.DataFrame):
        column_info = {}

        for col in df.columns:
            col_data = df[col]
            info = {
                'column_name': col,
                'data_type': str(col_data.dtype),
                'unique_count': col_data.nunique(),
                'total_count': len(col_data),
            }

            # Add sample values for non-numeric columns
            if col_data.dtype == 'object':
                info['sample_values'] = [str(v) for v in col_data.dropna().head(3).tolist()]

            column_info[col] = info

        return column_info
