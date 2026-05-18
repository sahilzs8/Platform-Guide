"""
Extractor Module

This module provides the core extraction functionality for the ETL pipeline.
It includes base classes and implementations for extracting data from various sources.
"""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Dict, Any, Optional
import os

# Fixed import paths to be relative to the current module
from .plugins.Plugin import get_plugin_instance
from .input.Input import get_input_source_instance
from .output.Output import get_output_source_instance
from .reader.Reader import get_file_reader_instance
from .DataFrameTransformer import DataFrameTransformer
from .Cleansing import Cleansing
from .enums import InputTypes, OutputTypes, PluginTypes


class Extractor(ABC):
    """
    Abstract base class for all data extractors.
    
    This class defines the interface that all extractor implementations must follow.
    Subclasses should implement the extract method to define their specific 
    extraction logic.
    """
    
    @abstractmethod
    def extract(self) -> Any:
        """
        Extract data from the configured source.
        
        Returns:
            Any: The extracted data in the format specified by the implementation
            
        Raises:
            NotImplementedError: If the method is not implemented by subclass
        """
        pass


class FileExtractor(Extractor):
    """
    File-based data extractor implementation.
    
    This class handles extraction of data from various file formats including
    CSV, Excel, and other structured data files. It supports transformation
    and cleansing operations as part of the extraction pipeline.
    
    Attributes:
        config (Dict[str, Any]): Configuration dictionary for extraction parameters
        transform_config (Optional[Dict[str, Any]]): Optional transformation configuration
        input_type (str): Type of input source (local, S3, etc.)
        s3_file_configs (Dict[str, Any]): Configuration for S3 file access
    """
    
    def __init__(self, config: Dict[str, Any], transform_config: Optional[Dict[str, Any]] = None):
        """
        Initialize the FileExtractor with configuration.
        
        Args:
            config (Dict[str, Any]): Configuration dictionary containing file path,
                                   format, delimiter, encoding, and other parameters
            transform_config (Optional[Dict[str, Any]]): Optional configuration for
                                                       data transformations
        """
        self.config = config
        self.transform_config = transform_config
        self.input_type = None
        self.s3_file_configs = {}
        # Initialize input_configs based on the provided config
        
    
    def extract(
        self, 
        input_type: str = None,
        output_type: str = None,
        plugin: str = None
    ) -> dict:
        """
        Extract data from the configured file source.
        
        This method orchestrates the complete extraction pipeline including:
        1. Data source acquisition
        2. File reading
        3. Data transformation
        4. Data cleansing
        5. Output generation
        
        Args:
            input_type (str, optional): Type of input source. Defaults to LOCAL
            output_type (str, optional): Type of output destination. Defaults to LOCAL  
            plugin (str, optional): Processing plugin to use. Defaults to PANDAS
            
        Returns:
            Any: The processed data output
            
        Raises:
            Exception: If any step in the extraction pipeline fails
        """
        # Set default values
        input_type = input_type or self.input_type or InputTypes.LOCAL.value
        output_type = output_type or OutputTypes.LOCAL.value
        plugin = plugin or PluginTypes.PANDAS.value
        
        timing_dict = {}
        start_time = datetime.now()
        
        try:
            # Step 1: Get input source and retrieve data
            input_source = get_input_source_instance(input_type)(self.config)
            local_file_path = input_source.get_data()
            timing_dict['input_acquisition'] = (datetime.now() - start_time).total_seconds()
            
            
            # Step 2: Initialize plugin and file reader
            plugin_object = get_plugin_instance(plugin)()
            file_reader = get_file_reader_instance(self.config["file_format"])(
                local_file_path, self.config, plugin_object
            )
            
            # Step 3: Read file
            read_start = datetime.now()
            file_object = file_reader.read_file()
            timing_dict['file_reading'] = (datetime.now() - read_start).total_seconds()
            
            # Step 4: Transform data
            transform_start = datetime.now()
            processed_file_object = DataFrameTransformer(
                file_object, self.config, self.transform_config
            ).process()
            timing_dict['transformation'] = (datetime.now() - transform_start).total_seconds()
            
            # Step 5: Cleanse data
            cleanse_start = datetime.now()
            cleansed_file_object = Cleansing(processed_file_object, self.config).cleanse()
            timing_dict['cleansing'] = (datetime.now() - cleanse_start).total_seconds()
            
            print("the Cleansing completed",cleansed_file_object)
            
            # Step 6: Generate output
            output_start = datetime.now()
            output_source = get_output_source_instance(output_type)(
                cleansed_file_object,self.config 
            )
            
            
            output = output_source.output_data()
            timing_dict['output_generation'] = (datetime.now() - output_start).total_seconds()
            
            # Calculate total processing time
            timing_dict['total_time'] = (datetime.now() - start_time).total_seconds()
            
            return {
                'data': output,
                'timing': timing_dict,
                'status': 'success'
            }
            
        except Exception as e:
            timing_dict['total_time'] = (datetime.now() - start_time).total_seconds()
            raise e
            return {
                'data': None,
                'timing': timing_dict,
                'status': 'error',
                'error': str(e)
            }
  