import pandas as pd
import numpy as np
import re
from typing import Dict, List, Any, Union, Optional, Callable
import ast
import operator
from functools import reduce, lru_cache
import logging
from app.services.logging_service import get_logger
from concurrent.futures import ThreadPoolExecutor, as_completed
import warnings
from dataclasses import dataclass
from enum import Enum
from app.schemas.json_query import SQLCompatibleQuery
# Configure logging
logging.basicConfig(level=logging.INFO)
logger = get_logger(__name__)
from app.etl_engine import JsonEngine
class DataType(Enum):
    """Supported data types for type conversion."""
    STRING = "string"
    INT = "int"
    INTEGER = "integer"
    DOUBLE = "double"
    FLOAT = "float"
    BOOLEAN = "boolean"
    DATETIME = "datetime"
    DATE = "date"
    TIMESTAMP = "timestamp"
    TIME = "time"

@dataclass
class ColumnConfig:
    """Structured configuration for a single column transformation."""
    target_name: str
    data_type: Optional[str] = None
    column_name: Optional[str] = None
    expression: Optional[str] = None
    date_format: Optional[Union[str, List[str]]] = None
    default_value: Optional[Any] = None
    description: Optional[str] = None
    
    def __post_init__(self):
        if not self.target_name:
            raise ValueError("target_name is required")
        
        # If no expression provided, use column_name as direct mapping
        if not self.expression and self.column_name:
            self.expression = self.column_name
        
        # Validate that we have either expression, column_name, or default_value
        if not self.expression and not self.column_name and self.default_value is None:
            raise ValueError("Either expression, columnName, or defaultValue is required")

class DataFrameExpressionEngine:
    """
    High-performance expression evaluation engine for DataFrame operations.
    
    Provides optimized parsing and evaluation of SQL-like expressions including:
    - Arithmetic operations (+, -, *, /, %, **)
    - String functions (upper, lower, trim, length, concat, replace, etc.)
    - Timestamp/Date functions (year, month, day, hour, minute, second, weekday, etc.)
    - Date arithmetic (date_add, date_sub, date_diff, age_years)
    - Timestamp conversions (unix_timestamp, from_timestamp, to_timestamp)
    - Current time functions (now, today, current_timestamp)
    - CASE WHEN conditional logic
    - LIKE pattern matching with wildcards (%, _)
    - IN clause filtering
    - Logical operators (AND, OR, NOT)
    - Comparison operators (=, !=, <, <=, >, >=)
    
    Features:
    - LRU caching for expression results and pattern compilation
    - Pre-compiled regex patterns for optimal performance
    - Vectorized operations using pandas methods
    - Support for multi-parameter functions with proper parsing
    - Comprehensive timestamp and date handling
    """
    
    def __init__(self):
        # Pre-compile regex patterns for better performance
        self._compile_regex_patterns()
        
        # Define supported operators with vectorized versions
        self.operators = {
            'AND': operator.and_,
            'OR': operator.or_,
            'NOT': operator.not_,
            '=': operator.eq,
            '!=': operator.ne,
            '<': operator.lt,
            '<=': operator.le,
            '>': operator.gt,
            '>=': operator.ge,
            '+': operator.add,
            '-': operator.sub,
            '*': operator.mul,
            '/': operator.truediv,
            '%': operator.mod,
            '**': operator.pow
        }
        
        # Define supported functions with vectorized versions
        self.functions = {
            'lower': lambda x: x.astype(str).str.lower(),
            'upper': lambda x: x.astype(str).str.upper(),
            'trim': lambda x: x.astype(str).str.strip(),
            'length': lambda x: x.astype(str).str.len(),
            'abs': lambda x: x.abs(),
            'round': lambda x: x.round(),
            'floor': lambda x: np.floor(x),
            'ceil': lambda x: np.ceil(x),
            'isnull': lambda x: x.isna(),
            'notnull': lambda x: x.notna(),
            'substring': lambda x, start, length: self._vectorized_substring(x, start, length),
            'concat': lambda *args: self._concat_function(*args),
            'replace': lambda x, old, new: x.astype(str).str.replace(old, new, regex=False),
            'split': lambda x, delimiter: x.astype(str).str.split(delimiter),
            'year': lambda x: pd.to_datetime(x).dt.year,
            'month': lambda x: pd.to_datetime(x).dt.month,
            'day': lambda x: pd.to_datetime(x).dt.day,
            'hour': lambda x: pd.to_datetime(x).dt.hour,
            'minute': lambda x: pd.to_datetime(x).dt.minute,
            'second': lambda x: pd.to_datetime(x).dt.second,
            'weekday': lambda x: pd.to_datetime(x).dt.dayofweek,
            'dayofweek': lambda x: pd.to_datetime(x).dt.dayofweek,
            'dayofyear': lambda x: pd.to_datetime(x).dt.dayofyear,
            'week': lambda x: pd.to_datetime(x).dt.isocalendar().week,
            'quarter': lambda x: pd.to_datetime(x).dt.quarter,
            'timestamp': lambda x: pd.to_datetime(x).astype('int64') // 10**9,  # Unix timestamp
            'date_format': lambda x, fmt: pd.to_datetime(x).dt.strftime(fmt),
            'date_add': lambda x, days: pd.to_datetime(x) + pd.Timedelta(days=days),
            'date_sub': lambda x, days: pd.to_datetime(x) - pd.Timedelta(days=days),
            'date_diff': lambda x, y: (pd.to_datetime(x) - pd.to_datetime(y)).dt.days,
            'now': lambda: pd.Timestamp.now(),
            'today': lambda: pd.Timestamp.now().normalize(),
            'age_years': lambda x: (pd.Timestamp.now() - pd.to_datetime(x)).dt.days // 365,
            'time_format': lambda x, fmt: pd.to_datetime(x).dt.strftime(fmt),
            'to_timestamp': lambda x: pd.to_datetime(x),
            'from_timestamp': lambda x: pd.to_datetime(x, unit='s'),
            'unix_timestamp': lambda x: pd.to_datetime(x).astype('int64') // 10**9,
            'cast': lambda x, type_name: self._cast_column(x, type_name),
            # Add regexp functions with proper null handling
            'regexp_replace': lambda x, pattern, replacement: pd.Series(
                x.fillna('').astype(str).str.replace(pattern, replacement, regex=True)
            ).where(x.notna(), np.nan),
            'regexp_extract': lambda x, pattern: pd.Series(
                x.fillna('').astype(str).str.extract(pattern, expand=False)
            ).where(x.notna(), np.nan),
            'regexp_contains': lambda x, pattern: x.fillna('').astype(str).str.contains(pattern, regex=True, na=False),
            'regexp_match': lambda x, pattern: x.fillna('').astype(str).str.match(pattern, na=False),
            # String manipulation functions
            'right': lambda x, n: self._right_function(x, n),
            'left': lambda x, n: self._left_function(x, n)
        }
        
        # Cache for compiled expressions
        self._expression_cache = {}
        self._case_when_cache = {}
    
    def _cast_column(self, x: pd.Series, type_name: str) -> pd.Series:
        """
        Vectorized function to cast a pandas Series to a specified type.
        Handles string conversion properly without unwanted formatting.
        """
        if type_name.lower() == 'string':
            return x.astype(str)
        elif type_name.lower() in ['int', 'integer']:
            # Clean numeric strings before conversion
            if x.dtype == 'object':  # String or mixed type
                cleaned = x.astype(str).str.replace(',', '').str.strip()
                return pd.to_numeric(cleaned, errors='coerce').astype('Int64')
            else:
                return pd.to_numeric(x, errors='coerce').astype('Int64')
        elif type_name.lower() in ['double', 'float']:
            # Clean numeric strings before conversion
            if x.dtype == 'object':  # String or mixed type
                cleaned = x.astype(str).str.replace(',', '').str.strip()
                return pd.to_numeric(cleaned, errors='coerce')
            else:
                return pd.to_numeric(x, errors='coerce')
        elif type_name.lower() == 'boolean':
            # Handle string representations of booleans
            string_series = x.astype(str).str.lower()
            mapped_result = string_series.map({
                'true': True, 'false': False, 
                '1': True, '0': False, 
                'yes': True, 'no': False,
                'active': True, 'inactive': False
            })
            return mapped_result.fillna(False).infer_objects(copy=False)
        else:
            # Fallback to string conversion for any other type
            return x.astype(str)
    
    def _vectorized_substring(self, x: pd.Series, start, length) -> pd.Series:
        """
        Vectorized substring function that handles both scalar and Series start positions.
        """
        x_str = x.astype(str)
        
        # Handle case where start is a Series (computed values)
        if isinstance(start, pd.Series):
            # Ensure start and x have the same index
            if not start.index.equals(x_str.index):
                start = start.reindex(x_str.index, fill_value=0)
            
            # Apply substring operation element-wise
            result = pd.Series(index=x_str.index, dtype='object')
            for idx in x_str.index:
                try:
                    start_pos = int(start.loc[idx]) if pd.notna(start.loc[idx]) else 0
                    len_val = int(length) if not isinstance(length, pd.Series) else int(length.loc[idx])
                    
                    # Ensure start_pos is not negative and within bounds
                    start_pos = max(0, start_pos)
                    text = str(x_str.loc[idx])
                    
                    if start_pos >= len(text):
                        result.loc[idx] = ""
                    else:
                        end_pos = start_pos + len_val
                        result.loc[idx] = text[start_pos:end_pos]
                except (ValueError, IndexError, TypeError):
                    result.loc[idx] = ""
            
            return result
        
        # Handle case where start is a scalar
        elif isinstance(start, (int, float)):
            start_pos = max(0, int(start))
            len_val = int(length)
            return x_str.str[start_pos:start_pos + len_val]
        
        else:
            # Fallback case
            try:
                start_pos = max(0, int(start))
                len_val = int(length)
                return x_str.str[start_pos:start_pos + len_val]
            except (ValueError, TypeError):
                return pd.Series([""] * len(x_str), index=x_str.index)
    
    def _right_function(self, x: pd.Series, n: int) -> pd.Series:
        """
        Get the rightmost N characters from each string (like SQL RIGHT function).
        More reliable than substring for getting suffixes.
        """
        x_str = x.astype(str)
        n = int(n)
        
        # Use pandas string slice from the right
        return x_str.str[-n:] if n > 0 else pd.Series([""] * len(x_str), index=x_str.index)
    
    def _left_function(self, x: pd.Series, n: int) -> pd.Series:
        """
        Get the leftmost N characters from each string (like SQL LEFT function).
        More reliable than substring for getting prefixes.
        """
        x_str = x.astype(str)
        n = int(n)
        
        # Use pandas string slice from the left
        return x_str.str[:n] if n > 0 else pd.Series([""] * len(x_str), index=x_str.index)
    
    def _concat_function(self, *args) -> pd.Series:
        """
        Concatenate multiple values (strings, Series, or literals) into a single string.
        Supports variable number of arguments like SQL CONCAT function.
        """
        if len(args) == 0:
            raise ValueError("concat function requires at least one argument")
        
        # Convert all arguments to string Series with consistent index
        result_series = None
        result_index = None
        
        for i, arg in enumerate(args):
            if isinstance(arg, pd.Series):
                # Convert Series to string
                str_series = arg.astype(str)
                if result_index is None:
                    result_index = str_series.index
                    result_series = str_series
                else:
                    # Ensure consistent indexing
                    if not str_series.index.equals(result_index):
                        str_series = str_series.reindex(result_index, fill_value='')
                    result_series = result_series + str_series
            else:
                # Handle literal values (strings, numbers, etc.)
                literal_str = str(arg)
                if result_series is None:
                    # If this is the first argument and it's a literal, we need to create a Series
                    # We can't determine the length yet, so we'll handle this after we find a Series
                    result_series = literal_str
                    result_index = None
                else:
                    if isinstance(result_series, str):
                        # Both previous and current are literals
                        result_series = result_series + literal_str
                    else:
                        # Previous is Series, current is literal
                        result_series = result_series + literal_str
        
        # If result_series is still a string (all arguments were literals), 
        # we need to convert it to a Series with appropriate length
        if isinstance(result_series, str):
            # This shouldn't happen in practice since at least one argument should be a Series
            # But we'll handle it by returning a single-value Series
            return pd.Series([result_series])
        
        return result_series
    
    def _extract_function_calls(self, param: str) -> List[str]:
        """
        Extract function calls from a parameter string, handling nested parentheses.
        Returns function calls in order from innermost to outermost for proper evaluation.
        """
        import re
        
        # Find function names followed by opening parenthesis
        func_pattern = r'(\w+)\('
        functions_found = []
        
        # Use a stack-based approach to handle nested parentheses
        i = 0
        while i < len(param):
            # Find next function call
            match = re.search(func_pattern, param[i:])
            if not match:
                break
            
            func_start = i + match.start()
            func_name = match.group(1)
            
            # Find the matching closing parenthesis
            paren_start = i + match.end() - 1  # Position of opening parenthesis
            paren_count = 0
            paren_end = paren_start
            
            for j in range(paren_start, len(param)):
                if param[j] == '(':
                    paren_count += 1
                elif param[j] == ')':
                    paren_count -= 1
                    if paren_count == 0:
                        paren_end = j
                        break
            
            if paren_count == 0:  # Found matching parenthesis
                func_call = param[func_start:paren_end + 1]
                functions_found.append(func_call)
                i = paren_end + 1
            else:
                i = paren_start + 1
        
        # Sort by length (innermost first) to handle nested calls properly
        functions_found.sort(key=len)
        
        return functions_found
    
    def _compile_regex_patterns(self):
        """Pre-compile regex patterns for better performance."""
        self.patterns = {
            'case_when': re.compile(
                r'CASE\s+WHEN\s+(.+?)\s+THEN\s+(.+?)\s+ELSE\s+(.+?)\s+END', 
                re.IGNORECASE | re.DOTALL
            ),
            'like': re.compile(r'(\w+)\s+LIKE\s+[\'"]([^\'"]+)[\'"]', re.IGNORECASE),
            'in_clause': re.compile(r'(\w+)\s+IN\s*\(([^)]+)\)', re.IGNORECASE),
            'null_condition': re.compile(r'(\w+)\s+(IS\s+(?:NOT\s+)?NULL)', re.IGNORECASE),
            'function_call': re.compile(r'(\w+)\((\w+)\)\s*([=!<>]+)\s*[\'"]([^\'"]*)[\'"]'),
            'simple_comparison': re.compile(r'(\w+)\s*([=!<>]+)\s*[\'"]([^\'"]*)[\'"]'),
            'numeric_comparison': re.compile(r'(\w+)\s*([=!<>]+)\s*([\d.]+)'),
            'function_value': re.compile(r'(\w+)\(([^)]+)\)'),
            'quoted_string': re.compile(r'[\'"]([^\'"]*)[\'"]'),
            'whitespace': re.compile(r'\s+')
        }
    
    @lru_cache(maxsize=1024)
    def _normalize_expression(self, expr: str) -> str:
        """Normalize expression by removing extra whitespace."""
        return self.patterns['whitespace'].sub(' ', expr.strip())
    
    def evaluate_case_when_expression(self, expr: str, df: pd.DataFrame) -> pd.Series:
        """Parse SQL-style CASE WHEN expressions with caching."""
        normalized_expr = self._normalize_expression(expr)
        
        # Check cache first
        cache_key = (normalized_expr, tuple(df.columns))
        if cache_key in self._case_when_cache:
            return self._case_when_cache[cache_key]
        
        # Parse multi-WHEN CASE expression
        if 'WHEN' in normalized_expr and 'THEN' in normalized_expr:
            # Split into parts
            parts = normalized_expr.split('WHEN')[1:]  # Skip the 'CASE' part
            
            # Initialize result with the ELSE value
            else_match = re.search(r'ELSE\s+(.+?)\s+END', normalized_expr, re.IGNORECASE)
            if else_match:
                else_value = else_match.group(1).strip().strip("'\"")
                result = pd.Series([else_value] * len(df), index=df.index)
            else:
                result = pd.Series([''] * len(df), index=df.index)
            
            # Process each WHEN clause
            for part in parts:
                if 'THEN' in part:
                    # Split on THEN
                    condition_part, then_part = part.split('THEN', 1)
                    condition = condition_part.strip()
                    then_value = then_part.split('WHEN')[0].split('ELSE')[0].strip().strip("'\"")
                    
                    # Evaluate condition
                    if 'regexp_match' in condition or 'regexp_contains' in condition:
                        # Extract function call with pattern
                        func_match = re.match(r'(\w+)\(([\w_]+),\s*[\'"]([^\'"]+)[\'"]\)', condition)
                        if func_match:
                            func_name = func_match.group(1)
                            column = func_match.group(2)
                            pattern = func_match.group(3)
                            
                            if func_name in self.functions and column in df.columns:
                                condition_result = self.functions[func_name](df[column], pattern)
                            else:
                                raise ValueError(f"Invalid function call: {condition}")
                        else:
                            raise ValueError(f"Invalid regex function syntax: {condition}")
                    else:
                        # Evaluate regular condition
                        condition_result = self.evaluate_condition(condition, df)
                    
                    # Evaluate THEN value as expression if it contains function calls or arithmetic operations
                    if ('(' in then_value and any(func in then_value.lower() for func in self.functions.keys())) or \
                       any(op in then_value for op in ['+', '-', '*', '/', '%', '**']):
                        then_result = self.evaluate_expression(then_value, df)
                    else:
                        then_result = then_value
                    
                    # Apply the condition
                    result = result.where(~condition_result, then_result)
        else:
            raise ValueError(f"Invalid CASE WHEN expression: {expr}")
        
        # Cache the result
        self._case_when_cache[cache_key] = result
        return result
    
    def evaluate_condition(self, condition: str, df: pd.DataFrame) -> pd.Series:
        """Evaluate a boolean condition with optimized pattern matching."""
        # Remove outer parentheses if they exist
        condition = condition.strip()
        if condition.startswith('(') and condition.endswith(')'):
            condition = condition[1:-1].strip()
        
        condition_upper = condition.upper()
        
        if 'LIKE' in condition_upper:
            return self.evaluate_like_condition(condition, df)
        elif ' IN ' in condition_upper:
            return self.evaluate_in_condition(condition, df)
        elif ' IS NULL' in condition_upper or ' IS NOT NULL' in condition_upper:
            return self.evaluate_null_condition(condition, df)
        else:
            return self.evaluate_logical_comparison(condition, df)
    
    def evaluate_like_condition(self, condition: str, df: pd.DataFrame) -> pd.Series:
        """Evaluate LIKE expressions with optimized regex conversion."""
        like_match = self.patterns['like'].match(condition)
        if not like_match:
            raise ValueError(f"Invalid LIKE expression: {condition}")
        
        column = like_match.group(1)
        pattern = like_match.group(2)
        
        # Convert SQL LIKE pattern to regex with caching
        regex_pattern = self._convert_like_to_regex(pattern)
        
        return df[column].astype(str).str.contains(regex_pattern, regex=True, na=False)
    
    @lru_cache(maxsize=256)
    def _convert_like_to_regex(self, pattern: str) -> str:
        """Convert SQL LIKE pattern to regex pattern with caching."""
        return pattern.replace('%', '.*').replace('_', '.')
    
    def evaluate_in_condition(self, condition: str, df: pd.DataFrame) -> pd.Series:
        """Evaluate IN expressions with optimized value parsing."""
        in_match = self.patterns['in_clause'].match(condition)
        if not in_match:
            raise ValueError(f"Invalid IN expression: {condition}")
        
        column = in_match.group(1)
        values_str = in_match.group(2)
        
        # Parse values using pre-compiled pattern
        values = self.patterns['quoted_string'].findall(values_str)
        
        return df[column].isin(values)
    
    def evaluate_null_condition(self, condition: str, df: pd.DataFrame) -> pd.Series:
        """Evaluate IS NULL and IS NOT NULL expressions with optimized pattern matching."""
        null_match = self.patterns['null_condition'].match(condition)
        if not null_match:
            raise ValueError(f"Invalid NULL condition: {condition}")
        
        column = null_match.group(1)
        null_operator = null_match.group(2).upper()
        
        # Check if column exists
        if column not in df.columns:
            raise ValueError(f"Column '{column}' not found in DataFrame")
        
        # Evaluate the condition
        if 'NOT' in null_operator:
            return df[column].notna()
        else:
            return df[column].isna()
    
    def evaluate_logical_comparison(self, condition: str, df: pd.DataFrame) -> pd.Series:
        """Evaluate comparison expressions with optimized logical operations."""
        condition_upper = condition.upper()
        
        if ' AND ' in condition_upper:
            parts = re.split(r'\s+AND\s+', condition, flags=re.IGNORECASE)
            results = [self.evaluate_atomic_comparison(part.strip(), df) for part in parts]
            return reduce(operator.and_, results)
        
        if ' OR ' in condition_upper:
            parts = re.split(r'\s+OR\s+', condition, flags=re.IGNORECASE)
            results = [self.evaluate_atomic_comparison(part.strip(), df) for part in parts]
            return reduce(operator.or_, results)
        
        return self.evaluate_atomic_comparison(condition, df)
    
    def evaluate_atomic_comparison(self, condition: str, df: pd.DataFrame) -> pd.Series:
        """Evaluate simple comparisons with optimized pattern matching."""
        # Handle function calls with regex pattern
        if 'regexp_match' in condition or 'regexp_contains' in condition:
            func_match = re.match(r'(\w+)\(([\w_]+),\s*[\'"]([^\'"]+)[\'"]\)', condition)
            if func_match:
                func_name = func_match.group(1)
                column = func_match.group(2)
                pattern = func_match.group(3)
                
                if func_name in self.functions and column in df.columns:
                    return self.functions[func_name](df[column], pattern)
        
        # Try function calls first
        func_match = self.patterns['function_call'].match(condition)
        if func_match:
            return self._evaluate_function_comparison(func_match, df)
        
        # Try simple column comparisons
        comp_match = self.patterns['simple_comparison'].match(condition)
        if comp_match:
            return self._evaluate_simple_column_comparison(comp_match, df)
        
        # Try numeric comparisons
        num_match = self.patterns['numeric_comparison'].match(condition)
        if num_match:
            return self._evaluate_numeric_comparison(num_match, df)
        
        raise ValueError(f"Unsupported comparison: {condition}")
    
    def _evaluate_function_comparison(self, match, df: pd.DataFrame) -> pd.Series:
        """Evaluate function-based comparisons."""
        func_name = match.group(1).lower()
        column = match.group(2)
        operator_symbol = match.group(3)
        value = match.group(4)
        
        if func_name in self.functions:
            column_data = self.functions[func_name](df[column])
            return self.operators[operator_symbol](column_data, value)
        
        raise ValueError(f"Unsupported function: {func_name}")
    
    def _evaluate_simple_column_comparison(self, match, df: pd.DataFrame) -> pd.Series:
        """Evaluate simple column comparisons."""
        column = match.group(1)
        operator_symbol = match.group(2)
        value = match.group(3)
        
        return self.operators[operator_symbol](df[column], value)
    
    def _evaluate_numeric_comparison(self, match, df: pd.DataFrame) -> pd.Series:
        """Evaluate numeric comparisons."""
        column = match.group(1)
        operator_symbol = match.group(2)
        value = float(match.group(3))
        
        return self.operators[operator_symbol](df[column], value)
    
    def evaluate_value(self, value: str, df: pd.DataFrame) -> Union[pd.Series, Any]:
        """Evaluate a value with optimized type detection."""
        value = value.strip()
        
        # Handle boolean literals
        if value.upper() in ['TRUE', 'FALSE']:
            return value.upper() == 'TRUE'
        
        # Handle numeric literals
        if value.replace('.', '').replace('-', '').isdigit():
            return float(value)
        
        # Handle string literals
        if (value.startswith("'") and value.endswith("'")) or (value.startswith('"') and value.endswith('"')):
            return value[1:-1]
        
        # Handle column references
        if value in df.columns:
            return df[value]
        
        # Handle function calls on columns
        func_match = self.patterns['function_value'].match(value)
        if func_match:
            return self._evaluate_function_value(func_match, df)
        
        return value
    
    def _evaluate_function_value(self, match, df: pd.DataFrame) -> pd.Series:
        """Evaluate function calls on column values."""
        func_name = match.group(1).lower()
        args_str = match.group(2)
        
        # Check if it's a simple single-parameter function
        if ',' not in args_str and args_str in df.columns:
            # Single column parameter
            if func_name in self.functions:
                return self.functions[func_name](df[args_str])
        else:
            # Multi-parameter function
            return self._evaluate_multi_parameter_function(func_name, args_str, df)
        
        raise ValueError(f"Unsupported function: {func_name}")
    
    def evaluate_expression(self, expr: str, df: pd.DataFrame) -> pd.Series:
        """Main entry point for expression evaluation with caching."""
        normalized_expr = self._normalize_expression(expr)
        
        # Check cache first
        cache_key = (normalized_expr, tuple(df.columns))
        if cache_key in self._expression_cache:
            return self._expression_cache[cache_key]
        
        # Handle CASE WHEN expressions
        if normalized_expr.upper().startswith('CASE WHEN'):
            result = self.evaluate_case_when_expression(normalized_expr, df)
        # Handle arithmetic expressions with function calls
        elif any(op in normalized_expr for op in ['+', '-', '*', '/', '%', '**']) and '(' in normalized_expr:
            result = self._evaluate_arithmetic_parameter(normalized_expr, df)
        # Handle function calls (but not simple column references)
        elif '(' in normalized_expr and any(func in normalized_expr.lower() for func in self.functions.keys()):
            result = self.evaluate_function_expression(normalized_expr, df)
        else:
            # Handle simple arithmetic expressions using pandas.eval
            try:
                result = df.eval(normalized_expr)
            except Exception as e:
                logger.warning(f"pandas.eval failed for '{normalized_expr}': {e}")
                result = self.evaluate_arithmetic(normalized_expr, df)
        
        # Cache the result
        self._expression_cache[cache_key] = result
        return result
    
    def evaluate_function_expression(self, expr: str, df: pd.DataFrame) -> pd.Series:
        """Evaluate expressions containing function calls."""
        # Handle simple function calls like upper(column)
        func_match = self.patterns['function_value'].match(expr.strip())
        if func_match:
            func_name = func_match.group(1).lower()
            column = func_match.group(2)
            
            if func_name in self.functions and column in df.columns:
                return self.functions[func_name](df[column])
        
        # Handle multi-parameter function calls with proper parenthesis handling
        # Find the function name and extract parameters with nested parenthesis support
        func_match = re.match(r'(\w+)\(', expr.strip())
        if func_match:
            func_name = func_match.group(1).lower()
            
            # Extract parameters by finding the matching closing parenthesis
            start_pos = expr.find('(') + 1
            paren_count = 0
            end_pos = start_pos
            
            for i, char in enumerate(expr[start_pos:], start_pos):
                if char == '(':
                    paren_count += 1
                elif char == ')':
                    if paren_count == 0:
                        end_pos = i
                        break
                    paren_count -= 1
            
            params_str = expr[start_pos:end_pos]
            
            if func_name in self.functions:
                return self._evaluate_multi_parameter_function(func_name, params_str, df)
        
        # Handle special timestamp functions
        if any(ts_func in expr.lower() for ts_func in ['now()', 'today()', 'current_timestamp']):
            return self._evaluate_timestamp_function(expr, df)
        
        # If no direct match, try to parse and evaluate manually
        raise ValueError(f"Unsupported function expression: {expr}")
    
    def _evaluate_multi_parameter_function(self, func_name: str, params_str: str, df: pd.DataFrame) -> pd.Series:
        """Evaluate functions with multiple parameters."""
        # Parse parameters using a more robust approach
        params = []
        current_param = ""
        in_quotes = False
        quote_char = None
        paren_count = 0
        
        for i, char in enumerate(params_str):
            if char in ['"', "'"] and not in_quotes:
                in_quotes = True
                quote_char = char
                current_param += char
            elif char == quote_char and in_quotes:
                in_quotes = False
                quote_char = None
                current_param += char
            elif char == '(' and not in_quotes:
                paren_count += 1
                current_param += char
            elif char == ')' and not in_quotes:
                paren_count -= 1
                current_param += char
            elif char == ',' and not in_quotes and paren_count == 0:
                params.append(current_param.strip())
                current_param = ""
            else:
                current_param += char
        
        # Don't forget the last parameter
        if current_param.strip():
            params.append(current_param.strip())
        
        # Evaluate parameters
        evaluated_params = []
        for param in params:
            param = param.strip()
            if param.startswith('"') and param.endswith('"'):
                # String literal - remove quotes
                evaluated_params.append(param[1:-1])
            elif param.startswith("'") and param.endswith("'"):
                # String literal - remove quotes
                evaluated_params.append(param[1:-1])
            elif param.replace('.', '').replace('-', '').isdigit():
                # Numeric literal
                evaluated_params.append(float(param))
            elif param in df.columns:
                # Column reference
                evaluated_params.append(df[param])
            elif any(op in param for op in ['+', '-', '*', '/', '%', '**']) or ('(' in param and ')' in param and not param.startswith('cast(')):
                # Handle arithmetic expressions and function calls in parameters (check this BEFORE the 'as' check)
                try:
                    # First try to evaluate as a complete expression (could be arithmetic or function call)
                    evaluated_param = self.evaluate_expression(param, df)
                    evaluated_params.append(evaluated_param)
                except Exception as e:
                    # Fallback to arithmetic parameter evaluation
                    try:
                        evaluated_param = self._evaluate_arithmetic_parameter(param, df)
                        evaluated_params.append(evaluated_param)
                    except Exception as e2:
                        # Final fallback to pandas eval
                        try:
                            evaluated_params.append(df.eval(param))
                        except:
                            evaluated_params.append(param)
            elif param.startswith('cast(') and param.endswith(')'):
                # Handle cast function calls like "cast(amount as string)"
                try:
                    # Extract the inner part of cast(...)
                    inner = param[5:-1]  # Remove 'cast(' and ')'
                    if ' as ' in inner:
                        parts = inner.split(' as ', 1)
                        column_name = parts[0].strip()
                        type_name = parts[1].strip()
                        if column_name in df.columns:
                            # Call cast function directly
                            cast_result = self.functions['cast'](df[column_name], type_name)
                            evaluated_params.append(cast_result)
                        else:
                            evaluated_params.append(param)
                    else:
                        evaluated_params.append(param)
                except Exception as e:
                    evaluated_params.append(param)
            elif ' as ' in param.lower():
                # Handle cast function parameters like "column as type"
                parts = param.split(' as ', 1)
                if len(parts) == 2:
                    column_name = parts[0].strip()
                    type_name = parts[1].strip()
                    if column_name in df.columns:
                        evaluated_params.append(df[column_name])
                        evaluated_params.append(type_name)
                    else:
                        evaluated_params.append(param)
                else:
                    evaluated_params.append(param)
            else:
                # Try to evaluate as expression or function call
                try:
                    if '(' in param and ')' in param:
                        # This might be a function call
                        result = self.evaluate_function_expression(param, df)
                        evaluated_params.append(result)
                    else:
                        # Try pandas eval for other expressions
                        evaluated_params.append(df.eval(param))
                except:
                    evaluated_params.append(param)
        
        # Call function with evaluated parameters
        if func_name in self.functions:
            try:
                # Debug logging for substring function
                if func_name == 'substring':
                    logger.debug(f"Substring function called with params: {[type(p).__name__ + ': ' + str(p)[:50] for p in evaluated_params]}")
                
                return self.functions[func_name](*evaluated_params)
            except TypeError as e:
                # Function doesn't accept these parameters
                logger.error(f"Invalid parameters for function {func_name}: {params} - {e}")
                logger.error(f"Evaluated params: {[type(p).__name__ + ': ' + str(p)[:50] for p in evaluated_params]}")
                raise ValueError(f"Invalid parameters for function {func_name}: {params} - {e}")
            except Exception as e:
                # Other errors (like regex errors)
                logger.error(f"Error in function {func_name}: {e}")
                logger.error(f"Params: {params}")
                logger.error(f"Evaluated params: {[type(p).__name__ + ': ' + str(p)[:50] for p in evaluated_params]}")
                raise ValueError(f"Error in function {func_name}: {e}")
        
        raise ValueError(f"Unknown function: {func_name}")
    
    def _evaluate_timestamp_function(self, expr: str, df: pd.DataFrame) -> pd.Series:
        """Evaluate timestamp-specific functions."""
        expr_lower = expr.lower().strip()
        
        if expr_lower in ['now()', 'current_timestamp', 'current_timestamp()']:
            return pd.Series([pd.Timestamp.now()] * len(df), index=df.index)
        elif expr_lower in ['today()', 'current_date', 'current_date()']:
            return pd.Series([pd.Timestamp.now().normalize()] * len(df), index=df.index)
        
        raise ValueError(f"Unknown timestamp function: {expr}")
    
    def _evaluate_arithmetic_parameter(self, param: str, df: pd.DataFrame) -> pd.Series:
        """
        Evaluate arithmetic expressions that may contain function calls.
        Handles expressions like: length(cast(rrn as string)) - 5
        """
        # Replace function calls with temporary placeholders and evaluate
        import re
        
        # Find all function calls in the parameter (handle nested parentheses)
        functions_found = self._extract_function_calls(param)
        
        if not functions_found:
            # No function calls, use pandas eval directly
            return df.eval(param)
        
        # Evaluate each function call and replace with result
        temp_param = param
        temp_results = {}
        
        for i, func_call in enumerate(functions_found):
            placeholder = f"__temp_result_{i}__"
            
            try:
                # Evaluate the function call
                result = self.evaluate_function_expression(func_call, df)
                temp_results[placeholder] = result
                
                # Replace function call with placeholder
                temp_param = temp_param.replace(func_call, placeholder)
                
            except Exception as e:
                logger.warning(f"Failed to evaluate function {func_call}: {e}")
                # If function evaluation fails, try to parse it as a simple expression
                temp_param = temp_param.replace(func_call, str(func_call))
        
        # Now evaluate the arithmetic expression with placeholders
        try:
            # Create a temporary dataframe with the function results
            temp_df = df.copy()
            for placeholder, result in temp_results.items():
                if isinstance(result, pd.Series):
                    temp_df[placeholder] = result
                else:
                    temp_df[placeholder] = result
            
            # Evaluate the arithmetic expression
            return temp_df.eval(temp_param)
            
        except Exception as e:
            logger.warning(f"Failed to evaluate arithmetic parameter '{param}': {e}")
            # Final fallback - return the original parameter as string
            return param
    
    def evaluate_arithmetic(self, expr: str, df: pd.DataFrame) -> pd.Series:
        """Evaluate arithmetic expressions with fallback parsing."""
        try:
            return df.eval(expr)
        except Exception as e:
            raise ValueError(f"Failed to evaluate expression '{expr}': {str(e)}")
    
    def clear_cache(self):
        """Clear all caches to free memory."""
        self._expression_cache.clear()
        self._case_when_cache.clear()
        self._normalize_expression.cache_clear()
        self._convert_like_to_regex.cache_clear()
    
    def get_cache_info(self) -> Dict[str, Any]:
        """Get information about cache usage for monitoring."""
        return {
            'expression_cache_size': len(self._expression_cache),
            'case_when_cache_size': len(self._case_when_cache),
            'normalize_cache_info': self._normalize_expression.cache_info(),
            'like_regex_cache_info': self._convert_like_to_regex.cache_info()
        }


class DataFrameTransformationProcessor:
    """
    Advanced DataFrame transformation processor with parallel processing capabilities.
    
    Processes JSON configuration files to apply complex transformations to DataFrames
    including computed columns, data type conversions, and expression evaluations.
    
    Features:
    - Parallel processing for multiple column transformations
    - Comprehensive error handling and logging
    - Performance metrics tracking
    - Support for various data types and conversions
    - Memory-efficient caching mechanisms
    
    Args:
        max_workers: Number of parallel workers for concurrent processing
        enable_parallel: Whether to enable parallel processing for multiple columns
    """
    
    def __init__(self, max_workers: int = 4, enable_parallel: bool = True):
        self.expression_engine = DataFrameExpressionEngine()
        self.max_workers = max_workers
        self.enable_parallel = enable_parallel
        
        # Enhanced type converters with validation
        self.type_converters = {
            DataType.STRING.value: self._convert_to_string,
            DataType.INT.value: self._convert_to_int,
            DataType.INTEGER.value: self._convert_to_int,  # Support both 'int' and 'integer'
            DataType.DOUBLE.value: self._convert_to_double,
            DataType.FLOAT.value: self._convert_to_float,
            DataType.BOOLEAN.value: self._convert_to_boolean,
            DataType.DATETIME.value: lambda x, date_format=None: self._convert_to_datetime(x, date_format),
            DataType.DATE.value: lambda x, date_format=None: self._convert_to_date(x, date_format),
            DataType.TIMESTAMP.value: self._convert_to_timestamp,
            DataType.TIME.value: self._convert_to_time
        }
        
        # Performance metrics
        self.metrics = {
            'columns_processed': 0,
            'errors': 0,
            'processing_time': 0.0
        }
    
    def _convert_to_string(self, x: pd.Series) -> pd.Series:
        """Convert Series to string preserving index."""
        original_index = x.index
        # Handle nan and None values properly
        result = x.copy()
        # Only convert non-null values to string
        mask = result.notna()
        result[mask] = result[mask].astype(str)
        # Keep null values as null
        result[~mask] = None
        if not result.index.equals(original_index):
            result.index = original_index
        return result
    
    def _convert_to_int(self, x: pd.Series) -> pd.Series:
        """Convert Series to int preserving index."""
        original_index = x.index
        # Clean numeric strings before conversion
        if x.dtype == 'object':  # String or mixed type
            cleaned = x.astype(str).str.replace(',', '').str.strip()
            result = pd.to_numeric(cleaned, errors='coerce').astype('Int64')
        else:
            result = pd.to_numeric(x, errors='coerce').astype('Int64')
        if not result.index.equals(original_index):
            result.index = original_index
        return result
    
    def _convert_to_double(self, x: pd.Series) -> pd.Series:
        """Convert Series to double preserving index."""
        original_index = x.index
        # Clean numeric strings before conversion
        if x.dtype == 'object':  # String or mixed type
            cleaned = x.astype(str).str.replace(',', '').str.strip()
            result = pd.to_numeric(cleaned, errors='coerce')
        else:
            result = pd.to_numeric(x, errors='coerce')
        if not result.index.equals(original_index):
            result.index = original_index
        return result
    
    def _convert_to_float(self, x: pd.Series) -> pd.Series:
        """Convert Series to float preserving index."""
        original_index = x.index
        # Clean numeric strings before conversion
        if x.dtype == 'object':  # String or mixed type
            cleaned = x.astype(str).str.replace(',', '').str.strip()
            result = pd.to_numeric(cleaned, errors='coerce')
        else:
            result = pd.to_numeric(x, errors='coerce')
        if not result.index.equals(original_index):
            result.index = original_index
        return result
    
    def _convert_to_datetime(self, x: pd.Series, date_format: Optional[Union[str, List[str]]] = None) -> pd.Series:
        """Convert Series to datetime preserving index with support for multiple date formats."""
        original_index = x.index

        # Handle Unix epoch integers or numeric-like strings
        numeric_series: Optional[pd.Series] = None
        if pd.api.types.is_numeric_dtype(x):
            numeric_series = pd.to_numeric(x, errors='coerce')
        elif self._is_numeric_like_series(x):
            numeric_series = pd.to_numeric(x, errors='coerce')
            if numeric_series.isna().all():
                numeric_series = None

        if numeric_series is not None:
            unit = self._infer_epoch_unit(numeric_series)
            result = pd.to_datetime(numeric_series, unit=unit, errors='coerce')
        else:
            # If no specific date format provided, use pandas default parsing
            if not date_format:
                result = pd.to_datetime(x, errors='coerce')
            else:
                # Handle multiple date formats
                if isinstance(date_format, list):
                    result = self._parse_datetime_with_multiple_formats(x, date_format)
                else:
                    # Single format
                    result = pd.to_datetime(x, format=date_format, errors='coerce')
        
        if not result.index.equals(original_index):
            result.index = original_index
        return result

    @staticmethod
    def _infer_epoch_unit(numeric_series: pd.Series) -> str:
        """Infer the appropriate pandas `unit` parameter for Unix epoch values."""
        non_null = numeric_series.dropna()
        if non_null.empty:
            return 's'
        max_abs_val = float(non_null.abs().max())
        if max_abs_val == 0:
            return 's'
        digit_length = len(str(int(max_abs_val)))
        if digit_length <= 10:
            return 's'
        if digit_length <= 13:
            return 'ms'
        if digit_length <= 16:
            return 'us'
        return 'ns'

    @staticmethod
    def _is_numeric_like_value(value: Any) -> bool:
        """Determine if a single value represents a numeric type."""
        if isinstance(value, (int, np.integer, float, np.floating)):
            return True
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return False
            if stripped[0] in '+-':
                stripped = stripped[1:]
            stripped = stripped.replace('.', '', 1)
            return stripped.isdigit()
        return False

    def _is_numeric_like_series(self, series: pd.Series) -> bool:
        """Check if a Series is composed of numeric-like values."""
        non_null = series.dropna()
        if non_null.empty:
            return False
        if pd.api.types.is_numeric_dtype(non_null):
            return True
        return non_null.map(self._is_numeric_like_value).all()
    
    def _parse_datetime_with_multiple_formats(self, x: pd.Series, date_formats: List[str]) -> pd.Series:
        """Parse datetime using multiple formats, trying each until one works."""
        original_index = x.index
        result = pd.Series([pd.NaT] * len(x), index=original_index)
        
        # Track which values have been successfully parsed
        parsed_mask = pd.Series([False] * len(x), index=original_index)
        
        for fmt in date_formats:
            if parsed_mask.all():
                # All values have been parsed successfully
                break
                
            # Try to parse unparsed values with current format
            unparsed_mask = ~parsed_mask
            if unparsed_mask.any():
                try:
                    # Parse only the unparsed values
                    unparsed_values = x[unparsed_mask]
                    parsed_values = pd.to_datetime(unparsed_values, format=fmt, errors='coerce')
                    
                    # Update result and mask for successfully parsed values
                    success_mask = parsed_values.notna()
                    result[unparsed_mask & success_mask] = parsed_values[success_mask]
                    parsed_mask[unparsed_mask & success_mask] = True
                    
                    logger.debug(f"Successfully parsed {success_mask.sum()} values with format '{fmt}'")
                    
                except Exception as e:
                    logger.debug(f"Failed to parse with format '{fmt}': {e}")
                    continue
        
        # If some values still couldn't be parsed, try pandas default parsing as fallback
        if not parsed_mask.all():
            unparsed_mask = ~parsed_mask
            if unparsed_mask.any():
                try:
                    unparsed_values = x[unparsed_mask]
                    fallback_parsed = pd.to_datetime(unparsed_values, errors='coerce')
                    
                    # Update result for values that could be parsed with fallback
                    success_mask = fallback_parsed.notna()
                    result[unparsed_mask & success_mask] = fallback_parsed[success_mask]
                    parsed_mask[unparsed_mask & success_mask] = True
                    
                    logger.debug(f"Fallback parsing successfully parsed {success_mask.sum()} additional values")
                    
                except Exception as e:
                    logger.debug(f"Fallback parsing failed: {e}")
        
        return result
    
    def _convert_to_date(self, x: pd.Series, date_format: Optional[Union[str, List[str]]] = None) -> pd.Series:
        """Convert Series to date preserving index with support for multiple date formats."""
        original_index = x.index
        # Use the enhanced datetime conversion and then extract date
        datetime_result = self._convert_to_datetime(x, date_format)
        result = datetime_result.dt.date
        if not result.index.equals(original_index):
            result.index = original_index
        return result
    
    def _convert_to_time(self, x: pd.Series) -> pd.Series:
        """Convert Series to time preserving index."""
        original_index = x.index
        result = pd.to_datetime(x, errors='coerce').dt.time
        if not result.index.equals(original_index):
            result.index = original_index
        return result

    def _convert_to_boolean(self, x: pd.Series) -> pd.Series:
        """Convert Series to boolean with proper handling of different types."""
        # Store original index for preservation
        original_index = x.index
        
        if x.dtype == 'bool':
            return x
        
        # Handle string representations
        if x.dtype == 'object':
            try:
                # Try to convert string representations of booleans
                string_series = x.astype(str).str.lower()
                mapped_result = string_series.map({
                    'true': True, 'false': False, 
                    '1': True, '0': False, 
                    'yes': True, 'no': False,
                    'active': True, 'inactive': False
                })
                result = mapped_result.fillna(False).infer_objects(copy=False)
                # Ensure index is preserved
                if not result.index.equals(original_index):
                    result.index = original_index
                return result
            except Exception:
                result = x.notna() & (x != '')
                # Ensure index is preserved
                if not result.index.equals(original_index):
                    result.index = original_index
                return result
        
        # Handle numeric types
        try:
            result = x.astype(bool)
            # Ensure index is preserved
            if not result.index.equals(original_index):
                result.index = original_index
            return result
        except Exception:
            # Fallback: treat non-zero/non-null as True
            result = x.notna() & (x != 0)
            # Ensure index is preserved
            if not result.index.equals(original_index):
                result.index = original_index
            return result
    
    def _convert_to_timestamp(self, x: pd.Series) -> pd.Series:
        """Convert Series to timestamp with proper handling of different formats."""
        try:
            # If already numeric, assume it's a Unix timestamp
            if pd.api.types.is_numeric_dtype(x):
                # Handle both seconds and milliseconds timestamps
                if x.max() > 1e10:  # Likely milliseconds
                    return pd.to_datetime(x, unit='ms', errors='coerce')
                else:  # Likely seconds
                    return pd.to_datetime(x, unit='s', errors='coerce')
            
            # If string or other format, try to parse as datetime first
            datetime_series = pd.to_datetime(x, errors='coerce')
            
            # Convert to Unix timestamp (seconds since epoch)
            return datetime_series.astype('int64') // 10**9
            
        except Exception:
            # Fallback: try direct datetime conversion and then to timestamp
            try:
                datetime_series = pd.to_datetime(x, errors='coerce')
                return datetime_series.astype('int64') // 10**9
            except Exception:
                # Return NaN for unparseable values
                return pd.Series([pd.NaT] * len(x), index=x.index)
    
    def transform_dataframe(self, df: pd.DataFrame, config: Dict[str, Any]) -> pd.DataFrame:
        """
        Transform a DataFrame with optimized performance and parallel processing.
        
        Args:
            df: Input DataFrame
            config: Configuration dictionary with column definitions
            
        Returns:
            Transformed DataFrame with columns named according to targetName
        """
        import time
        start_time = time.time()
        
        # Memory safety check for large datasets
        memory_mb = df.memory_usage(deep=True).sum() / (1024 * 1024)
        if memory_mb > 500:  # 500MB threshold
            logger.warning(f"Large dataset detected ({memory_mb:.1f}MB). Consider processing in chunks.")
            # Automatically disable parallel processing for very large datasets to prevent memory issues
            if memory_mb > 1000:  # 1GB threshold
                self.enable_parallel = False
                logger.info("Disabled parallel processing due to large dataset size.")
        
        # Clear cache to ensure consistent results
        if hasattr(self, '_clear_cache_before_processing') and self._clear_cache_before_processing:
            self.expression_engine.clear_cache()
        
        # Create a new DataFrame with only the target columns
        df_transformed = pd.DataFrame(index=df.index)
        column_configs = self._parse_transformation_config(config)
        
        if self.enable_parallel and len(column_configs) > 1:
            df_transformed = self._apply_transformations_in_parallel(df, df_transformed, column_configs)
        else:
            df_transformed = self._apply_transformations_sequentially(df, df_transformed, column_configs)
        
        self.metrics['processing_time'] = time.time() - start_time
        self.metrics['columns_processed'] = len(column_configs)
        
        logger.info(f"Transformation completed: {self.metrics['columns_processed']} columns, "
                   f"{self.metrics['errors']} errors, {self.metrics['processing_time']:.2f}s")
        logger.info(f"Final columns: {list(df_transformed.columns)}")
        
        return df_transformed
    
    def _parse_transformation_config(self, config: Dict[str, Any]) -> List[ColumnConfig]:
        """Parse and validate configuration into structured objects."""
        column_configs = []
        
        for col_config in config.get("columns", []):
            try:
                # Extract fields with proper null handling
                target_name = col_config.get("targetName")
                column_name = col_config.get("columnName")
                expression = col_config.get("expression")
                data_type = col_config.get("dataType")
                date_format = col_config.get("date_format")
                default_value = col_config.get("defaultValue")
                description = col_config.get("description")
                
                # Handle null values properly
                if expression == "null" or expression == "" or expression is None:
                    expression = None
                if default_value == "null" or default_value == "":
                    default_value = None
                if date_format == "null" or date_format == "":
                    date_format = None
                
                column_config = ColumnConfig(
                    target_name=target_name,
                    column_name=column_name,
                    expression=expression,
                    data_type=data_type,
                    date_format=date_format,
                    default_value=default_value,
                    description=description
                )
                column_configs.append(column_config)
            except Exception as e:
                logger.error(f"Invalid column config: {e}")
                self.metrics['errors'] += 1
                continue
        
        return column_configs
    
    def _apply_transformations_sequentially(self, source_df: pd.DataFrame, target_df: pd.DataFrame, column_configs: List[ColumnConfig]) -> pd.DataFrame:
        """Transform DataFrame sequentially, creating target columns directly."""
        for column_config in column_configs:
            try:
                self._apply_single_column_transformation(source_df, target_df, column_config)
            except Exception as e:
                logger.error(f"Error processing column {column_config.target_name}: {e}")
                self.metrics['errors'] += 1
                continue
        
        return target_df
    
    def _apply_transformations_in_parallel(self, source_df: pd.DataFrame, target_df: pd.DataFrame, column_configs: List[ColumnConfig]) -> pd.DataFrame:
        """Transform DataFrame using parallel processing, creating target columns directly."""
        results = {}
        
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            # Submit all column processing tasks
            future_to_config = {
                executor.submit(self._process_single_column_transformation, source_df, column_config): column_config
                for column_config in column_configs
            }
            
            # Collect results as they complete
            for future in as_completed(future_to_config):
                config = future_to_config[future]
                try:
                    column_name, column_data = future.result()
                    results[column_name] = column_data
                except Exception as e:
                    logger.error(f"Error processing column {config.target_name}: {e}")
                    self.metrics['errors'] += 1
        
        # Add all computed columns to target DataFrame in the same order as config
        for config in column_configs:
            column_name = config.target_name
            if column_name in results:
                column_data = results[column_name]
                if column_data is not None and isinstance(column_data, pd.Series):
                    target_df[column_name] = column_data
                else:
                    logger.warning(f"Skipping invalid column data for {column_name}")
        
        return target_df
    
    def _process_single_column_transformation(self, source_df: pd.DataFrame, column_config: ColumnConfig) -> tuple:
        """Process a single column for parallel execution using source DataFrame."""
        try:
            # Handle direct column mapping (when expression is just a column name)
            if column_config.expression and column_config.expression in source_df.columns:
                # Direct column mapping
                result = source_df[column_config.expression].copy()
            elif column_config.column_name and column_config.column_name in source_df.columns:
                # Direct column mapping using columnName
                result = source_df[column_config.column_name].copy()
            elif column_config.expression:
                # Expression evaluation
                try:
                    result = self.expression_engine.evaluate_expression(column_config.expression, source_df)
                except Exception as e:
                    logger.warning(f"Expression evaluation failed for {column_config.target_name}: {e}")
                    # Fallback to default value or NaN
                    if column_config.default_value is not None:
                        result = pd.Series([column_config.default_value] * len(source_df), index=source_df.index)
                    else:
                        result = pd.Series([np.nan] * len(source_df), index=source_df.index)
            else:
                # No expression, use default value if provided
                if column_config.default_value is not None:
                    result = pd.Series([column_config.default_value] * len(source_df), index=source_df.index)
                else:
                    # Create empty column with NaN values
                    result = pd.Series([np.nan] * len(source_df), index=source_df.index)
            
            # Ensure result is a Series
            if not isinstance(result, pd.Series):
                if isinstance(result, (list, np.ndarray)):
                    result = pd.Series(result, index=source_df.index)
                else:
                    # Scalar value
                    result = pd.Series([result] * len(source_df), index=source_df.index)
            
            # Apply default value for NaN entries if default_value is specified
            if column_config.default_value is not None:
                result = result.fillna(column_config.default_value)
            
            # Store the original index before type conversion
            original_index = result.index
            
            # Apply type conversion
            if column_config.data_type and column_config.data_type.lower() in self.type_converters:
                try:
                    # Pass date_format for datetime and date types
                    if column_config.data_type.lower() in ['datetime', 'date']:
                        result = self.type_converters[column_config.data_type.lower()](result, column_config.date_format)
                    else:
                        result = self.type_converters[column_config.data_type.lower()](result)
                    # Ensure the converted result maintains the correct index
                    if isinstance(result, pd.Series) and not result.index.equals(original_index):
                        result.index = original_index
                except Exception as e:
                    logger.warning(f"Type conversion failed for {column_config.target_name}: {e}")
            
            # Ensure final result has the correct index
            if isinstance(result, pd.Series) and not result.index.equals(source_df.index):
                result.index = source_df.index
            
            return column_config.target_name, result
        
        except Exception as e:
            logger.error(f"Error processing column {column_config.target_name}: {e}")
            # Return a Series with default value or NaN values on error
            if column_config.default_value is not None:
                return column_config.target_name, pd.Series([column_config.default_value] * len(source_df), index=source_df.index)
            else:
                return column_config.target_name, pd.Series([np.nan] * len(source_df), index=source_df.index)
    
    def _apply_single_column_transformation(self, source_df: pd.DataFrame, target_df: pd.DataFrame, column_config: ColumnConfig) -> None:
        """Add a single computed column to the target DataFrame using source DataFrame."""
        logger.info(f"Processing column: {column_config.target_name}")
        
        # Handle direct column mapping (when expression is just a column name)
        if column_config.expression and column_config.expression in source_df.columns:
            # Direct column mapping
            result = source_df[column_config.expression].copy()
            logger.info(f"Direct mapping: {column_config.expression} -> {column_config.target_name}")
        elif column_config.column_name and column_config.column_name in source_df.columns:
            # Direct column mapping using columnName
            result = source_df[column_config.column_name].copy()
            logger.info(f"Direct mapping: {column_config.column_name} -> {column_config.target_name}")
        elif column_config.expression:
            # Expression evaluation
            try:
                result = self.expression_engine.evaluate_expression(column_config.expression, source_df)
                logger.info(f"Expression evaluated: {column_config.expression}")
            except Exception as e:
                logger.warning(f"Expression evaluation failed for {column_config.target_name}: {e}")
                # Fallback to default value or NaN
                if column_config.default_value is not None:
                    result = pd.Series([column_config.default_value] * len(source_df), index=source_df.index)
                else:
                    result = pd.Series([np.nan] * len(source_df), index=source_df.index)
        else:
            # No expression, use default value if provided
            if column_config.default_value is not None:
                result = pd.Series([column_config.default_value] * len(source_df), index=source_df.index)
                logger.info(f"Using default value: {column_config.default_value}")
            else:
                # Create empty column with NaN values
                result = pd.Series([np.nan] * len(source_df), index=source_df.index)
                logger.info(f"Created empty column with NaN values")
        
        # Ensure result is a Series or compatible type
        if not isinstance(result, pd.Series):
            if isinstance(result, (list, np.ndarray)):
                result = pd.Series(result, index=source_df.index)
            else:
                # Scalar value
                result = pd.Series([result] * len(source_df), index=source_df.index)
        
        # Apply default value for NaN entries if default_value is specified
        if column_config.default_value is not None:
            result = result.fillna(column_config.default_value)
        
        # Store the original index before type conversion
        original_index = result.index
        
        # Convert to specified data type
        if column_config.data_type and column_config.data_type.lower() in self.type_converters:
            try:
                # Pass date_format for datetime and date types
                if column_config.data_type.lower() in ['datetime', 'date']:
                    result = self.type_converters[column_config.data_type.lower()](result, column_config.date_format)
                else:
                    result = self.type_converters[column_config.data_type.lower()](result)
                # Ensure the converted result maintains the correct index
                if isinstance(result, pd.Series) and not result.index.equals(original_index):
                    result.index = original_index
                logger.info(f"Type conversion applied: {column_config.data_type}")
            except Exception as e:
                logger.warning(f"Could not convert {column_config.target_name} to {column_config.data_type}: {e}")
        
        # Ensure final result has the correct index before assignment
        if isinstance(result, pd.Series) and not result.index.equals(source_df.index):
            result.index = source_df.index
        
        # Add the column to the target DataFrame with the target name
        target_df[column_config.target_name] = result
    
    def get_metrics(self) -> Dict[str, Any]:
        """Get performance metrics."""
        return self.metrics.copy()
    
    def enable_deterministic_mode(self):
        """Enable deterministic mode for consistent results across runs."""
        self._clear_cache_before_processing = True
        
    def disable_deterministic_mode(self):
        """Disable deterministic mode for better performance."""
        self._clear_cache_before_processing = False
    
    def clear_cache(self):
        """Clear expression engine cache."""
        self.expression_engine.clear_cache()
    
    def transform_dataframe_in_chunks(self, df: pd.DataFrame, config: Dict[str, Any], 
                                     chunk_size: int = 10000) -> pd.DataFrame:
        """
        Transform very large DataFrames by processing in chunks to avoid memory issues.
        
        Args:
            df: Input DataFrame
            config: Configuration dictionary with column definitions
            chunk_size: Number of rows to process at once
            
        Returns:
            Transformed DataFrame with new computed columns
        """
        if len(df) <= chunk_size:
            return self.transform_dataframe(df, config)
        
        logger.info(f"Processing large DataFrame ({len(df)} rows) in chunks of {chunk_size}")
        
        # Process chunks and collect results
        transformed_chunks = []
        for i in range(0, len(df), chunk_size):
            end_idx = min(i + chunk_size, len(df))
            chunk = df.iloc[i:end_idx].copy()
            
            # Keep the original data values intact, don't reset index
            # This preserves the actual data values in columns like 'id'
            
            # Clear caches before each chunk to prevent stale data issues
            self.expression_engine.clear_cache()
            
            # Transform the chunk (preserving original data)
            transformed_chunk = self.transform_dataframe(chunk, config)
            
            transformed_chunks.append(transformed_chunk)
            logger.info(f"Processed chunk {i//chunk_size + 1}/{(len(df) + chunk_size - 1)//chunk_size} (rows {i}-{end_idx-1})")
        
        # Concatenate all chunks
        result = pd.concat(transformed_chunks, ignore_index=False)
        
        logger.info(f"Completed chunk processing: {len(result)} total rows")
        return result


# Convenience functions
def apply_column_transformations(df: pd.DataFrame, config: Dict[str, Any], 
                                max_workers: int = 4, enable_parallel: bool = True,
                                deterministic: bool = False) -> pd.DataFrame:
    """
    Apply column transformations to a DataFrame using the transformation processor.
    
    Args:
        df: Input DataFrame
        config: Configuration dictionary with transformation rules
        max_workers: Number of parallel workers for concurrent processing
        enable_parallel: Whether to enable parallel processing for multiple columns
        deterministic: Whether to ensure deterministic results (may impact performance)
        
    Returns:
        Transformed DataFrame with new computed columns
    """
    processor = DataFrameTransformationProcessor(max_workers=max_workers, enable_parallel=enable_parallel)
    
    if deterministic:
        processor.enable_deterministic_mode()
    
    return processor.transform_dataframe(df, config)

# Backward compatibility functions
def add_computed_columns(df: pd.DataFrame, config: dict) -> pd.DataFrame:
    """Legacy function for backward compatibility with existing code."""
    return apply_column_transformations(df, config)

# Additional convenience function with shorter name
def transform_dataframe(df: pd.DataFrame, config: Dict[str, Any], 
                       max_workers: int = 4, enable_parallel: bool = True,
                       deterministic: bool = False) -> pd.DataFrame:
    """Alias for apply_column_transformations for shorter function name."""
    return apply_column_transformations(df, config, max_workers, enable_parallel, deterministic)

# Performance monitoring decorator
def monitor_execution_time(func: Callable) -> Callable:
    """Decorator to monitor and log function execution time."""
    def execution_timer(*args, **kwargs):
        import time
        start_time = time.time()
        result = func(*args, **kwargs)
        end_time = time.time()
        execution_time = end_time - start_time
        logger.info(f"{func.__name__} executed in {execution_time:.2f} seconds")
        return result
    return execution_timer

def transform_df_sqlcompatible(df: pd.DataFrame, json_query: SQLCompatibleQuery) -> pd.DataFrame | None:
    """
    Transform DataFrame with SQL-compatible expressions.
    
    Args:
        df: Input DataFrame
        json_query: Json Query compatible with JsonEngine
        
    Returns:
        Transformed DataFrame with new computed columns
    """
    try:
        with JsonEngine(json_query) as je:
            logger.info(f"Executing  transformation on DataFrame with query: {je.sql}")
            je.register({"table_name":df})
            result_df = je.exec_query()
        return result_df
    except Exception as e:
        logger.error(f"Error transforming DataFrame with SQL-compatible expressions: {e}")
        return None

# TODO: Move this to etl_engine
def generate_sql_from_json_query(json_query: SQLCompatibleQuery|Dict) -> str | None:
    """
    Generate SQL query from SQLCompatibleQuery object.
    
    Args:
        json_query: SQLCompatibleQuery object containing the query structure
        
    Returns:
        str: Generated SQL query string
    """
    try:
        if isinstance(json_query, dict):
            json_query = SQLCompatibleQuery(**json_query)
        elif not isinstance(json_query, SQLCompatibleQuery):
            raise ValueError("Input must be a SQLCompatibleQuery object or a dictionary")
        logger.info(f"Input JSON query: {json_query.model_dump(exclude_none=True)}")
        sql = JsonEngine(json_query).sql
        return sql
    except Exception as e:
        logger.error(f"Error generating SQL from JSON query: {e}")
        return None
    
    
