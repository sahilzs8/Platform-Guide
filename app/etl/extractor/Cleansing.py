"""
Data Cleansing Module

This module provides comprehensive data cleansing capabilities for the ETL pipeline.
It handles various data quality operations including null value handling, special character
removal, column naming standardization, and data type conversions.
"""

import re
from typing import List, Dict, Any

from .plugins.Plugin import Plugin


class Cleansing:
    """
    A comprehensive data cleansing engine for DataFrames.
    
    This class handles various data quality operations including:
    - Null value removal and handling
    - Data type standardization
    - Special character removal and replacement
    - Column naming standardization
    - Index creation for unique identification
    
    Attributes:
        config (Dict[str, Any]): Configuration dictionary for cleansing operations
        file_object (Plugin): The plugin instance containing the data
        replace_chars (List[str]): Characters to be replaced with empty strings
        remove_chars (List[str]): Null-like values to be removed
        regex_chars (List[str]): Regex patterns for character removal
    """
    
    def __init__(self, file_object: Plugin, config: Dict[str, Any]):
        """
        Initialize the Cleansing engine.
        
        Args:
            file_object (Plugin): Plugin instance containing the DataFrame(s) to cleanse
            config (Dict[str, Any]): Configuration dictionary for cleansing operations
        """
        self.config = config
        self.file_object = file_object
        
        # Define characters and patterns for cleansing
        self.replace_chars = ["|", "(", ")"]
        self.remove_chars = ["nan", "NaN", "na", "null", "<NA>", "<na>"]
        self.regex_chars = [r"\r", r"\n", r"\t"]
    
    def cleanse(self) -> Plugin:
        """
        Execute the complete data cleansing pipeline.
        
        This method applies a comprehensive set of cleansing operations to all DataFrames
        in the file_object including:
        1. Remove empty rows and columns
        2. Convert all data to string type
        3. Standardize column names
        4. Remove special characters
        5. Handle null-like values
        6. Create unique identifiers
        
        Returns:
            Plugin: The plugin instance with cleansed DataFrames
        """
        for df_key, df in self.file_object.file_dic.items():
            
            # Apply cleansing operations step by step
            df = self._remove_empty_data(df)
            df = self._standardize_data_types(df)
            df = self._standardize_column_names(df)
            df = self._remove_special_characters(df)
            df = self._handle_null_values(df)
            df = self._format_newlines(df)
            df = self._add_unique_identifier(df)
            self.file_object.file_dic[df_key] = df
        
        # Clean up any temporary DataFrames
        self._cleanup_temporary_data()
        
        return self.file_object
    
    def _remove_empty_data(self, df: Any) -> Any:
        """
        Remove completely empty rows and columns from the DataFrame.
        
        Args:
            df: The DataFrame to process
            
        Returns:
            Any: The DataFrame with empty data removed
        """
        print("Dropping all empty and blank columns")
        return self.file_object.dropna(df, axis=0, how="all")
    
    def _standardize_data_types(self, df: Any) -> Any:
        """
        Convert all data in the DataFrame to string type for consistent processing.
        
        Args:
            df: The DataFrame to process
            
        Returns:
            Any: The DataFrame with standardized data types
        """
        print("Converting all data to string")
        return self.file_object.astype(df, str)
    
    def _standardize_column_names(self, df: Any) -> Any:
        """
        Standardize column names by handling columns that start with digits.
        
        Columns starting with digits are prefixed with 'temp' to ensure
        valid column naming conventions.
        
        Args:
            df: The DataFrame to process
            
        Returns:
            Any: The DataFrame with standardized column names
        """
        # Find columns whose names start with a digit
        cols_to_rename = [col for col in df.columns if re.match(r'^\d', str(col))]
        
        # Rename columns by adding 'temp' prefix
        rename_dict = {}
        for col in cols_to_rename:
            new_col = f"temp{col}"
            print(f"Renaming column '{col}' to '{new_col}' because it starts with a digit.")
            rename_dict[col] = new_col
        
        if rename_dict:
            df = df.rename(columns=rename_dict)
        
        return df
    
    def _remove_special_characters(self, df: Any) -> Any:
        """
        Remove special characters from the DataFrame data.
        
        This method removes various special characters and regex patterns
        that can interfere with data processing.
        
        Args:
            df: The DataFrame to process
            
        Returns:
            Any: The DataFrame with special characters removed
        """
        print("Removing special characters")
        
        # Remove special characters using string replacement
        for char in self.replace_chars:
            df = self.file_object.replace(df, char, "")
        
        # Remove terminating characters using regex
        print("Removing terminating characters")
        for r_char in self.regex_chars:
            df = self.file_object.replace(df, r_char, "", regex=True)
        
        # Apply function-based character removal for more complex patterns
        print("Applying function-based character removal")
        for char in self.replace_chars:
            df = self.file_object.apply_function(
                df, 
                lambda x: x.replace(str(char), "") if x else x
            )
        
        return df
    
    def _handle_null_values(self, df: Any) -> Any:
        """
        Handle various representations of null values in the DataFrame.
        
        This method identifies and removes common null value representations
        including 'nan', 'null', 'NaN', etc.
        
        Args:
            df: The DataFrame to process
            
        Returns:
            Any: The DataFrame with null values handled
        """
        print("Handling null-like values")
        
        for char in self.remove_chars:
            df = self.file_object.apply_function(
                df, 
                lambda x: "" if x and str(x).lower().strip() == char.lower() else x
            )
        
        return df
    
    def _format_newlines(self, df: Any) -> Any:
        """
        Format and remove newline characters from the DataFrame.
        
        Args:
            df: The DataFrame to process
            
        Returns:
            Any: The DataFrame with formatted newlines
        """
        print("Removing newline characters")
        return self.file_object.format_new_line(df)
    
    def _add_unique_identifier(self, df: Any) -> Any:
        """
        Add a unique identifier column to the DataFrame.
        
        This method creates an index column that provides unique identification
        for each row in the DataFrame.
        
        Args:
            df: The DataFrame to process
            
        Returns:
            Any: The DataFrame with unique identifier column added
        """
        print("Adding Unique ID")
        return self.file_object.create_index_column(df)
    
    def _cleanup_temporary_data(self) -> None:
        """
        Remove temporary DataFrames that are no longer needed.
        
        This method cleans up any temporary data structures created during
        the cleansing process.
        """
        temporary_keys = ["skip_df"]
        for key in temporary_keys:
            if key in self.file_object.file_dic:
                self.file_object.file_dic.pop(key)
    
    def configure_cleansing_rules(
        self, 
        replace_chars: List[str] = None,
        remove_chars: List[str] = None,
        regex_chars: List[str] = None
    ) -> None:
        """
        Configure custom cleansing rules.
        
        This method allows customization of the cleansing rules by providing
        custom lists of characters and patterns to handle.
        
        Args:
            replace_chars (List[str], optional): Characters to replace with empty strings
            remove_chars (List[str], optional): Null-like values to remove
            regex_chars (List[str], optional): Regex patterns for character removal
        """
        if replace_chars is not None:
            self.replace_chars = replace_chars
        if remove_chars is not None:
            self.remove_chars = remove_chars
        if regex_chars is not None:
            self.regex_chars = regex_chars
    
    def get_cleansing_summary(self) -> Dict[str, Any]:
        """
        Get a summary of the cleansing configuration.
        
        Returns:
            Dict[str, Any]: Summary of current cleansing rules and configuration
        """
        return {
            "replace_chars": self.replace_chars,
            "remove_chars": self.remove_chars,
            "regex_chars": self.regex_chars,
            "config": self.config
        }
        