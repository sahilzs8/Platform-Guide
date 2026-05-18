"""
ETL Extractor Module

A standalone module for data extraction, transformation, and cleansing operations.
This module provides a comprehensive ETL pipeline with support for various file formats,
data sources, and transformation operations.

Main Components:
- Extractor: Base classes for data extraction
- DataFrameTransformer: Data transformation operations
- Cleansing: Data cleansing and sanitization
- Plugins: Pluggable data processing backends
- Readers: File format readers
- Input/Output: Data source and destination handlers

Usage:
    from app.etl.extractor import FileExtractor, DataFrameTransformer, Cleansing
    from app.etl.extractor.enums import InputTypes, OutputTypes, PluginTypes
"""

from .Extractor import Extractor, FileExtractor
from .DataFrameTransformer import DataFrameTransformer
from .Cleansing import Cleansing
from .enums import InputTypes, OutputTypes, PluginTypes

__version__ = "1.0.0"
__author__ = "ETL Team"

__all__ = [
    "Extractor",
    "FileExtractor", 
    "DataFrameTransformer",
    "Cleansing",
    "InputTypes",
    "OutputTypes", 
    "PluginTypes",
]
