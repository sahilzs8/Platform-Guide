"""
DataFrame Transformer Module

This module provides comprehensive data transformation capabilities for the ETL pipeline.
It handles various transformation operations including column formatting, data type conversions,
file splitting, and custom transformations based on configuration.
"""

from typing import Dict, Any, Optional, List
import numpy as np

from .plugins.Plugin import Plugin
from .utils.utils import date_parse


class DataFrameTransformer:
    """
    A comprehensive data transformation engine for DataFrames.
    
    This class handles various transformation operations including:
    - File splitting based on configuration
    - Column formatting and renaming
    - Data type conversions
    - Custom transformations (date parsing, forward fill, etc.)
    - Multi-configuration processing for complex datasets
    
    Attributes:
        configs (Dict[str, Any]): Configuration dictionary for transformations
        file_object (Plugin): The plugin instance containing the data
        transform_config (Optional[Dict[str, Any]]): Additional transformation configurations
    """
    
    def __init__(
        self, 
        file_object: Plugin, 
        configs: Dict[str, Any], 
        transform_config: Optional[Dict[str, Any]] = None
    ):
        """
        Initialize the DataFrameTransformer.
        
        Args:
            file_object (Plugin): Plugin instance containing the DataFrame(s) to transform
            configs (Dict[str, Any]): Configuration dictionary for transformation operations
            transform_config (Optional[Dict[str, Any]]): Additional transformation configurations
                                                        for specific operations like date parsing
        """
        self.configs = configs
        self.file_object = file_object
        self.transform_config = transform_config
        
    def process(self) -> Plugin:
        """
        Execute the complete transformation pipeline.
        
        This method orchestrates all transformation steps based on the provided configuration:
        1. Handle file splitting if configured
        2. Remove unwanted data keys
        3. Apply transformations to each DataFrame
        4. Execute custom transformations if specified
        
        Returns:
            Plugin: The plugin instance with transformed DataFrames
        """
        multi_config = self._is_multiconfig()
        
        # Handle file splitting operations
        self._handle_file_splitting(multi_config)
        
        # Remove unwanted keys from the file dictionary
        self._remove_unwanted_keys()
        
        # Process each DataFrame in the file dictionary
        for df_key, df in self.file_object.file_dic.items():
            df = self._apply_basic_transformations(df)
            df = self._apply_configuration_based_transformations(df, df_key, multi_config)
            df = self._apply_custom_transformations(df, df_key, multi_config)
            self.file_object.file_dic[df_key] = df
            
        return self.file_object
    
    def _handle_file_splitting(self, multi_config: bool) -> None:
        """
        Handle file splitting operations based on configuration.
        
        Args:
            multi_config (bool): Whether the configuration supports multiple DataFrames
        """
        if "split_files" not in self.configs:
            return
            
        if self._is_split_file_multiconfig():
            # Handle multi-configuration file splitting
            split_files = self.configs.get("split_files")
            if not split_files:
                print("Warning: split_files configuration not found")
                return
                
            for df_key in split_files.keys():
                if df_key not in self.file_object.file_dic:
                    continue
                    
                df = self.file_object.file_dic[df_key]
                split_dfs = self.file_object.split_file(df, self.configs["split_files"][df_key])
                
                # Add split DataFrames with new keys
                for split_df_key, split_df in split_dfs.items():
                    self.file_object.file_dic[f"{df_key}_{split_df_key}"] = split_df
                    
                # Remove original DataFrame
                self.file_object.file_dic.pop(df_key)
        else:
            # Handle single configuration file splitting
            split_files_config = self.configs.get("split_files")
            if not split_files_config:
                print("Warning: split_files configuration not found")
                return
                
            df_key = self.configs["file_upload_type"]
            if df_key in self.file_object.file_dic:
                df = self.file_object.file_dic[df_key]
                split_dfs = self.file_object.split_file(df, split_files_config)
                
                # Replace original with split DataFrames
                for split_df_key, split_df in split_dfs.items():
                    self.file_object.file_dic[split_df_key] = split_df
                    
                self.file_object.file_dic.pop(df_key)
    
    def _remove_unwanted_keys(self) -> None:
        """Remove unwanted keys from the file dictionary."""
        for key in self._get_keys_to_ignore():
            if key in self.file_object.file_dic:
                self.file_object.file_dic.pop(key)
    
    def _apply_basic_transformations(self, df: Any) -> Any:
        """
        Apply basic transformations that are common to all DataFrames.
        
        Args:
            df: The DataFrame to transform
            
        Returns:
            Any: The transformed DataFrame
        """
        # Check if column cleaning should be skipped
        if self.configs.get('skip_column_cleaning', False):
            print("Column cleaning skipped - preserving original column names")
            return df
        
        # Apply column cleaning as before
        return self.file_object.format_column_names(df)
    
    def _apply_configuration_based_transformations(
        self, 
        df: Any, 
        df_key: str, 
        multi_config: bool
    ) -> Any:
        """
        Apply transformations based on configuration settings.
        
        Args:
            df: The DataFrame to transform
            df_key (str): The key identifying this DataFrame
            multi_config (bool): Whether using multi-configuration mode
            
        Returns:
            Any: The transformed DataFrame
        """
        if multi_config:
            df = self._apply_multi_config_transformations(df, df_key)
        else:
            df = self._apply_single_config_transformations(df)
            
        return df
    
    def _apply_multi_config_transformations(self, df: Any, df_key: str) -> Any:
        """
        Apply transformations for multi-configuration mode.
        
        Args:
            df: The DataFrame to transform
            df_key (str): The key identifying this DataFrame
            
        Returns:
            Any: The transformed DataFrame
        """
        # Apply internal row skipping
        if "internal_skip" in self.configs and df_key in self.configs["internal_skip"]:
            df = self.file_object.skip_rows(df, int(self.configs["internal_skip"][df_key]))
            
        # Remove rows from the end
        if "remove_from_last" in self.configs and df_key in self.configs["remove_from_last"]:
            df = self.file_object.remove_last_rows(df, int(self.configs["remove_from_last"][df_key]))
            
        # Remove repeated headers
        if "repeated_headers" in self.configs and df_key in self.configs["repeated_headers"]:
            df = self.file_object.remove_repeated_headers(df)
            
        # Read till keyword
        if "readTillKey" in self.configs and df_key in self.configs["readTillKey"]:
            df = self._apply_read_till_keyword(df, self.configs["readTillKey"][df_key])
            
        return df
    
    def _apply_single_config_transformations(self, df: Any) -> Any:
        """
        Apply transformations for single configuration mode.
        
        Args:
            df: The DataFrame to transform
            
        Returns:
            Any: The transformed DataFrame
        """
        # Apply internal row skipping
        if "internal_skip" in self.configs:
            df = self.file_object.skip_rows(df, int(self.configs["internal_skip"]))
            
        # Remove rows from the end
        if "remove_from_last" in self.configs:
            df = self.file_object.remove_last_rows(df, int(self.configs["remove_from_last"]))
            
        # Remove repeated headers
        if "repeated_headers" in self.configs:
            df = self.file_object.remove_repeated_headers(df)
            
        # Read till keyword
        if "readTillKey" in self.configs:
            df = self._apply_read_till_keyword(df, self.configs["readTillKey"])
            
        return df
    
    def _apply_read_till_keyword(self, df: Any, keyword: str) -> Any:
        """
        Apply read-till-keyword transformation.
        
        Args:
            df: The DataFrame to transform
            keyword (str): The keyword to search for
            
        Returns:
            Any: The transformed DataFrame
        """
        index = self.file_object.find_by_keyword_bottom_up(df, keyword)
        if index >= 0:
            # Convert index label to position and exclude the keyword row and everything after
            position = df.index.get_loc(index) if index in df.index else -1
            if position >= 0:
                df = df.iloc[:position]
        return df
    
    def _apply_custom_transformations(self, df: Any, df_key: str, multi_config: bool) -> Any:
        """
        Apply custom transformations based on transform_config.
        
        Args:
            df: The DataFrame to transform
            df_key (str): The key identifying this DataFrame
            multi_config (bool): Whether using multi-configuration mode
            
        Returns:
            Any: The transformed DataFrame
        """
        if self.transform_config is None:
            return df
            
        if multi_config and df_key in self.transform_config:
            return self._transform_data(df, self.transform_config[df_key])
        elif not multi_config:
            return self._transform_data(df, self.transform_config)
            
        return df
    
    def _transform_data(self, df: Any, transform_options: List[Dict[str, Any]]) -> Any:
        """
        Apply specific transformation operations to the DataFrame.
        
        Args:
            df: The DataFrame to transform
            transform_options (List[Dict[str, Any]]): List of transformation configurations
            
        Returns:
            Any: The transformed DataFrame
        """
        if not transform_options:
            return df
            
        for transform_item in transform_options:
            transform_type = transform_item.get("type")
            
            if transform_type == "parse_date":
                df = self._apply_date_parsing(df, transform_item)
            elif transform_type == "dynamic_date":
                df = self._apply_dynamic_date_parsing(df, transform_item)
            elif transform_type == "forward_fill":
                df = self._apply_forward_fill(df, transform_item)
            # Add more transformation types as needed
                
        return df
    
    def _apply_date_parsing(self, df: Any, transform_item: Dict[str, Any]) -> Any:
        """
        Apply date parsing transformation to a specific column.
        
        Args:
            df: The DataFrame to transform
            transform_item (Dict[str, Any]): Configuration for date parsing
            
        Returns:
            Any: The transformed DataFrame
        """
        column_name = transform_item['column_name']
        column_value = self.file_object.format_column(
            df, column_name, lambda x: date_parse(str(x))
        )
        return self.file_object.add_column(df, column_name, column_value)
    
    def _apply_dynamic_date_parsing(self, df: Any, transform_item: Dict[str, Any]) -> Any:
        """
        Apply dynamic date parsing to multiple columns.
        
        Args:
            df: The DataFrame to transform
            transform_item (Dict[str, Any]): Configuration for dynamic date parsing
            
        Returns:
            Any: The transformed DataFrame
        """
        columns = transform_item['columns']
        for column_name in columns:
            column_value = self.file_object.format_column(
                df, 
                column_name, 
                lambda x: date_parse(str(x)) if (x and x != "") else x
            )
            new_column_name = f"{column_name}_dynamic_date"
            df = self.file_object.add_column(df, new_column_name, column_value)
        return df
    
    def _apply_forward_fill(self, df: Any, transform_item: Dict[str, Any]) -> Any:
        """
        Apply forward fill transformation to a column.
        
        Args:
            df: The DataFrame to transform
            transform_item (Dict[str, Any]): Configuration for forward fill
            
        Returns:
            Any: The transformed DataFrame
        """
        column_to_fill = transform_item["column_to_fill"]
        return self.file_object.forward_fill_column(df, column_to_fill)
    
    def _is_multiconfig(self) -> bool:
        """
        Check if the configuration supports multiple DataFrames.
        
        Returns:
            bool: True if multi-configuration is enabled, False otherwise
        """
        multi_config_keys = ["sheets", "dynamic_sheets", "split_files", "segment_split"]
        return any(key in self.configs for key in multi_config_keys)
    
    def _is_split_file_multiconfig(self) -> bool:
        """
        Check if file splitting is configured for multiple DataFrames.
        
        Returns:
            bool: True if split file multi-configuration is enabled, False otherwise
        """
        return any(key in self.configs for key in ["sheets", "dynamic_sheets"])
    
    def _get_keys_to_ignore(self) -> List[str]:
        """
        Get the list of keys that should be ignored/removed from processing.
        
        Returns:
            List[str]: List of keys to ignore
        """
        return ["skip_df"]
    

