"""
Utility Functions Module

This module provides utility functions for data processing and transformation
operations used throughout the ETL extractor pipeline.
"""

import dateparser
from datetime import timezone
import re
from typing import List

# Regex patterns for text cleaning
REMOVE_ONE_WORD_BEFORE_EQUALS = r'\b\w+\s*='  # Matches the last word before '=' and the '=' sign
REMOVE_EVERYTHING_AFTER_EQUALS = r'=\s*.*'  # Matches everything after '=' including the '=' sign
SPECIAL_CHAR_PATTERN = r'[^a-zA-Z0-9\u4e00-\u9faf\u3040-\u309f\u30a0-\u30ff]'  # Non-alphanumeric characters
REMOVE_CHARACTER_ENCLOSED = r'\[.*?\]|\(.*?\)'  # Content within brackets and parentheses


def check_substring(input_string: str, value: str, position: str, case_sensitive: bool = True) -> bool:
    """
    Check if a substring exists in a string at a specific position.
    
    Args:
        input_string (str): The string to search in
        value (str): The substring to search for
        position (str): Position type - 'prefix', 'suffix', 'exact', or 'contains'
        case_sensitive (bool): Whether the search should be case-sensitive
        
    Returns:
        bool: True if substring is found at the specified position, False otherwise
    """
    position = position.lower()
    
    if not case_sensitive:
        input_string = input_string.lower()
        value = value.lower()
    
    if len(input_string) < len(value):
        return False
    
    if position == 'prefix':
        return input_string[:len(value)] == value
    elif position == 'suffix':
        return input_string[-len(value):] == value
    elif position == 'exact':
        return input_string == value
    else:  # 'contains' or any other value
        return value in input_string


def date_parse(date_string: str) -> str:
    """
    Parse a date string and convert it to UTC timezone string format.
    
    Args:
        date_string (str): The date string to parse
        
    Returns:
        str: UTC timezone formatted date string
        
    Raises:
        Exception: If date parsing fails
    """
    try:
        parsed_date = dateparser.parse(date_string)
        if parsed_date is None:
            return date_string  # Return original if parsing fails
        utc_date = parsed_date.astimezone(timezone.utc)
        return str(utc_date)
    except Exception:
        return date_string  # Return original string if any error occurs


def remove_newline(text: str) -> str:
    """
    Remove newline characters from text.
    
    Args:
        text (str): The text to process
        
    Returns:
        str: Text with newline characters removed
    """
    if not text:
        return text
    return text.replace('\n', '').replace('\r', '').replace('\t', ' ')


def clean_name(col_name: str) -> str:
    """
    Clean and standardize column names for data processing.
    
    This function performs comprehensive column name cleaning including:
    1. Convert to lowercase
    2. Remove newline characters
    3. Remove content after '=' sign
    4. Remove words before '=' sign
    5. Remove content in brackets and parentheses
    6. Replace special characters with underscores
    7. Handle empty results
    
    Args:
        col_name (str): The column name to clean
        
    Returns:
        str: Cleaned and standardized column name
    """
    if not col_name:
        return "custom_column"
    
    # 1) Convert to lowercase
    cleaned_name = col_name.lower()
    
    # 2) Remove newline characters
    cleaned_name = remove_newline(cleaned_name)
    
    original_name = cleaned_name
    
    # 3) Remove everything after '=' (including '=')
    cleaned_name = re.sub(REMOVE_EVERYTHING_AFTER_EQUALS, '', cleaned_name)
    
    # Add '=' back if content was removed
    if cleaned_name != original_name.lower():
        cleaned_name += '='
    
    # 4) Remove the last word before '=' (if it exists)
    cleaned_name = re.sub(REMOVE_ONE_WORD_BEFORE_EQUALS, '', cleaned_name)
    
    # 5) Remove all characters enclosed in parentheses () and square brackets []
    cleaned_name = re.sub(REMOVE_CHARACTER_ENCLOSED, '', cleaned_name)
    
    # 6) Remove leading and trailing spaces
    cleaned_name = cleaned_name.strip()
    
    # 7) Replace all spaces and special characters with '_'
    cleaned_name = re.sub(SPECIAL_CHAR_PATTERN, '_', cleaned_name)
    
    # Handle empty results
    if not cleaned_name or cleaned_name == '_':
        cleaned_name = "custom_column"
    
    return cleaned_name


def rename_duplicate_columns(columns: List[str]) -> List[str]:
    """
    Rename duplicate columns by adding numeric suffixes.
    
    This function identifies duplicate column names (case-insensitive) and
    appends numeric suffixes to make them unique.
    
    Args:
        columns (List[str]): List of column names
        
    Returns:
        List[str]: List of column names with duplicates renamed
    """
    if not columns:
        return columns
    
    duplicate_counter = {}
    result_columns = []
    
    for col in columns:
        if not col:
            col = "unnamed_column"
        
        lower_col = col.lower()
        
        if lower_col in duplicate_counter:
            duplicate_counter[lower_col] += 1
            new_col = f"{col}-{duplicate_counter[lower_col]}"
        else:
            duplicate_counter[lower_col] = 0
            new_col = col
        
        result_columns.append(new_col)
    
    return result_columns


def validate_column_name(col_name: str) -> bool:
    """
    Validate if a column name meets basic requirements.
    
    Args:
        col_name (str): Column name to validate
        
    Returns:
        bool: True if valid, False otherwise
    """
    if not col_name or not isinstance(col_name, str):
        return False
    
    # Check if starts with digit (invalid)
    if col_name[0].isdigit():
        return False
    
    # Check if contains only valid characters
    if not re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', col_name):
        return False
    
    return True


def sanitize_column_name(col_name: str) -> str:
    """
    Sanitize a column name to ensure it's valid for data processing.
    
    Args:
        col_name (str): Column name to sanitize
        
    Returns:
        str: Sanitized column name
    """
    if not col_name:
        return "unnamed_column"
    
    # Clean the name first
    sanitized = clean_name(col_name)
    
    # Ensure it doesn't start with a digit
    if sanitized and sanitized[0].isdigit():
        sanitized = f"col_{sanitized}"
    
    # Validate the result
    if not validate_column_name(sanitized):
        sanitized = "custom_column"
    
    return sanitized


# Maintain backward compatibility
def date_parese(date_string: str) -> str:
    """
    Deprecated: Use date_parse instead.
    
    Args:
        date_string (str): The date string to parse
        
    Returns:
        str: UTC timezone formatted date string
    """
    return date_parse(date_string)


def removeNewLine(text: str) -> str:
    """
    Deprecated: Use remove_newline instead.
    
    Args:
        text (str): The text to process
        
    Returns:
        str: Text with newline characters removed
    """
    return remove_newline(text)
