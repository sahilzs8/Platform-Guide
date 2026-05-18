import re
from typing import Dict, List, Optional
from app.schemas.configurations import DerivedColumnConfig, AllowedDataType 


class ExcelToPySparkConverter:
    """
    Utility class to convert Excel formulas to equivalent PySpark SQL expressions.
    Supports common Excel functions like LEFT, RIGHT, SUBSTITUTE, CONCAT, SUM, SUMIF, etc.
    """
    
    def __init__(self):
        # Mapping of Excel functions to PySpark equivalents
        self.function_mapping = {
            'LEFT': self._convert_left,
            'RIGHT': self._convert_right,
            'MID': self._convert_mid,
            'SUBSTITUTE': self._convert_substitute,
            'CONCAT': self._convert_concat,
            'CONCATENATE': self._convert_concatenate,
            'UPPER': self._convert_upper,
            'LOWER': self._convert_lower,
            'TRIM': self._convert_trim,
            'LEN': self._convert_len,
            'SUM': self._convert_sum,
            'SUMIF': self._convert_sumif,
            'IF': self._convert_if,
            'ISNULL': self._convert_isnull,
            'ISBLANK': self._convert_isblank,
            'AND': self._convert_and,
            'OR': self._convert_or,
            'NOT': self._convert_not,
        }
    
    def convert_excel_formula_to_pyspark(
        self, 
        excel_formula: str, 
        column_names: List[str], 
        target_column_name: str
    ) -> DerivedColumnConfig:
        """
        Convert an Excel formula to a PySpark expression and return a DerivedColumnConfig.
        
        Args:
            excel_formula: Excel formula string (e.g., "=LEFT(A1,3)")
            column_names: List of available column names in the DataFrame
            target_column_name: Name for the derived column
            
        Returns:
            DerivedColumnConfig object with the converted PySpark expression
        """
        try:
            # Remove leading = if present
            formula = excel_formula.strip()
            if formula.startswith('='):
                formula = formula[1:]
            
            # Replace cell references with column names
            pyspark_expression = self._replace_cell_references(formula, column_names)
            
            # Convert Excel functions to PySpark
            pyspark_expression = self._convert_functions(pyspark_expression)
            
            # Infer data type based on the expression
            data_type = self._infer_data_type(pyspark_expression)
            
            # Below DerivedColumnConfig is no longer compatible with revised DervivedColumnConfig
            return DerivedColumnConfig(
                columnName=target_column_name,
                dataType=data_type,
                targetName=target_column_name,
                expression=pyspark_expression
            )
            
        except Exception as e:
            raise ValueError(f"Failed to convert Excel formula: {str(e)}")
    
    def _replace_cell_references(self, formula: str, column_names: List[str]) -> str:
        """
        Replace Excel cell references (A1, B2, etc.) with actual column names.
        Assumes columns are mapped alphabetically (A=first column, B=second, etc.)
        """
        # Pattern to match cell references like A1, B2, C10, etc.
        cell_pattern = r'\b([A-Z]+)(\d+)\b'
        
        def replace_cell(match):
            col_letter = match.group(1)
            # Convert column letter to index (A=0, B=1, etc.)
            col_index = 0
            for i, char in enumerate(reversed(col_letter)):
                col_index += (ord(char) - ord('A') + 1) * (26 ** i)
            col_index -= 1  # Convert to 0-based index
            
            if 0 <= col_index < len(column_names):
                return column_names[col_index]
            else:
                raise ValueError(f"Column reference {match.group(0)} is out of range")
        
        return re.sub(cell_pattern, replace_cell, formula)
    
    def _convert_functions(self, expression: str) -> str:
        """
        Convert Excel functions to PySpark equivalents.
        """
        # Pattern to match function calls: FUNCTION_NAME(args)
        function_pattern = r'\b([A-Z]+)\s*\('
        
        # Find all function matches and replace them from right to left to avoid position shifts
        matches = []
        for match in re.finditer(function_pattern, expression):
            func_name = match.group(1)
            if func_name in self.function_mapping:
                # Find the complete function call with balanced parentheses
                start_pos = match.start()
                paren_count = 0
                end_pos = start_pos
                
                for i in range(match.end() - 1, len(expression)):
                    if expression[i] == '(':
                        paren_count += 1
                    elif expression[i] == ')':
                        paren_count -= 1
                        if paren_count == 0:
                            end_pos = i + 1
                            break
                
                if paren_count == 0:
                    full_function = expression[start_pos:end_pos]
                    replacement = self.function_mapping[func_name](full_function)
                    matches.append((start_pos, end_pos, replacement))
        
        # Apply replacements from right to left to avoid position shifts
        result = expression
        for start_pos, end_pos, replacement in sorted(matches, key=lambda x: x[0], reverse=True):
            result = result[:start_pos] + replacement + result[end_pos:]
        
        return result
    
    def _extract_function_args(self, function_call: str) -> List[str]:
        """
        Extract arguments from a function call string.
        """
        # Remove function name and outer parentheses
        start = function_call.find('(') + 1
        end = function_call.rfind(')')
        args_str = function_call[start:end]
        
        if not args_str.strip():
            return []
        
        # Simple comma splitting (doesn't handle nested functions perfectly)
        args = []
        paren_count = 0
        current_arg = ""
        
        for char in args_str:
            if char == ',' and paren_count == 0:
                args.append(current_arg.strip())
                current_arg = ""
            else:
                if char == '(':
                    paren_count += 1
                elif char == ')':
                    paren_count -= 1
                current_arg += char
        
        if current_arg.strip():
            args.append(current_arg.strip())
        
        return args
    
    # Function conversion methods
    def _convert_left(self, function_call: str) -> str:
        """Convert LEFT(text, num_chars) to substring(text, 1, num_chars)"""
        args = self._extract_function_args(function_call)
        if len(args) != 2:
            raise ValueError(f"LEFT function requires 2 arguments, got {len(args)}")
        return f"substring({args[0]}, 1, {args[1]})"
    
    def _convert_right(self, function_call: str) -> str:
        """Convert RIGHT(text, num_chars) to substring(text, -num_chars)"""
        args = self._extract_function_args(function_call)
        if len(args) != 2:
            raise ValueError(f"RIGHT function requires 2 arguments, got {len(args)}")
        return f"substring({args[0]}, length({args[0]}) - {args[1]} + 1, {args[1]})"
    
    def _convert_mid(self, function_call: str) -> str:
        """Convert MID(text, start, length) to substring(text, start, length)"""
        args = self._extract_function_args(function_call)
        if len(args) != 3:
            raise ValueError(f"MID function requires 3 arguments, got {len(args)}")
        return f"substring({args[0]}, {args[1]}, {args[2]})"
    
    def _convert_substitute(self, function_call: str) -> str:
        """Convert SUBSTITUTE(text, old_text, new_text) to regexp_replace(text, old_text, new_text)"""
        args = self._extract_function_args(function_call)
        if len(args) < 3:
            raise ValueError(f"SUBSTITUTE function requires at least 3 arguments, got {len(args)}")
        return f"regexp_replace({args[0]}, {args[1]}, {args[2]})"
    
    def _convert_concat(self, function_call: str) -> str:
        """Convert CONCAT(text1, text2, ...) to concat(text1, text2, ...)"""
        args = self._extract_function_args(function_call)
        if len(args) < 2:
            raise ValueError(f"CONCAT function requires at least 2 arguments, got {len(args)}")
        return f"concat({', '.join(args)})"
    
    def _convert_concatenate(self, function_call: str) -> str:
        """Convert CONCATENATE(text1, text2, ...) to concat(text1, text2, ...)"""
        return self._convert_concat(function_call)
    
    def _convert_upper(self, function_call: str) -> str:
        """Convert UPPER(text) to upper(text)"""
        args = self._extract_function_args(function_call)
        if len(args) != 1:
            raise ValueError(f"UPPER function requires 1 argument, got {len(args)}")
        return f"upper({args[0]})"
    
    def _convert_lower(self, function_call: str) -> str:
        """Convert LOWER(text) to lower(text)"""
        args = self._extract_function_args(function_call)
        if len(args) != 1:
            raise ValueError(f"LOWER function requires 1 argument, got {len(args)}")
        return f"lower({args[0]})"
    
    def _convert_trim(self, function_call: str) -> str:
        """Convert TRIM(text) to trim(text)"""
        args = self._extract_function_args(function_call)
        if len(args) != 1:
            raise ValueError(f"TRIM function requires 1 argument, got {len(args)}")
        return f"trim({args[0]})"
    
    def _convert_len(self, function_call: str) -> str:
        """Convert LEN(text) to length(text)"""
        args = self._extract_function_args(function_call)
        if len(args) != 1:
            raise ValueError(f"LEN function requires 1 argument, got {len(args)}")
        return f"length({args[0]})"
    
    def _convert_sum(self, function_call: str) -> str:
        """Convert SUM(range) to sum(column)"""
        args = self._extract_function_args(function_call)
        if len(args) != 1:
            raise ValueError(f"SUM function requires 1 argument, got {len(args)}")
        return f"sum({args[0]})"
    
    def _convert_sumif(self, function_call: str) -> str:
        """Convert SUMIF(range, criteria, sum_range) to CASE WHEN criteria THEN sum_range ELSE 0 END"""
        args = self._extract_function_args(function_call)
        if len(args) != 3:
            raise ValueError(f"SUMIF function requires 3 arguments, got {len(args)}")
        return f"CASE WHEN {args[1]} THEN {args[2]} ELSE 0 END"
    
    def _convert_if(self, function_call: str) -> str:
        """Convert IF(condition, true_value, false_value) to CASE WHEN condition THEN true_value ELSE false_value END"""
        args = self._extract_function_args(function_call)
        if len(args) != 3:
            raise ValueError(f"IF function requires 3 arguments, got {len(args)}")
        return f"CASE WHEN {args[0]} THEN {args[1]} ELSE {args[2]} END"
    
    def _convert_isnull(self, function_call: str) -> str:
        """Convert ISNULL(value) to value IS NULL"""
        args = self._extract_function_args(function_call)
        if len(args) != 1:
            raise ValueError(f"ISNULL function requires 1 argument, got {len(args)}")
        return f"({args[0]} IS NULL)"
    
    def _convert_isblank(self, function_call: str) -> str:
        """Convert ISBLANK(value) to (value IS NULL OR value = '')"""
        args = self._extract_function_args(function_call)
        if len(args) != 1:
            raise ValueError(f"ISBLANK function requires 1 argument, got {len(args)}")
        return f"({args[0]} IS NULL OR {args[0]} = '')"
    
    def _convert_and(self, function_call: str) -> str:
        """Convert AND(condition1, condition2, ...) to (condition1 AND condition2 AND ...)"""
        args = self._extract_function_args(function_call)
        if len(args) < 2:
            raise ValueError(f"AND function requires at least 2 arguments, got {len(args)}")
        return f"({' AND '.join(args)})"
    
    def _convert_or(self, function_call: str) -> str:
        """Convert OR(condition1, condition2, ...) to (condition1 OR condition2 OR ...)"""
        args = self._extract_function_args(function_call)
        if len(args) < 2:
            raise ValueError(f"OR function requires at least 2 arguments, got {len(args)}")
        return f"({' OR '.join(args)})"
    
    def _convert_not(self, function_call: str) -> str:
        """Convert NOT(condition) to NOT (condition)"""
        args = self._extract_function_args(function_call)
        if len(args) != 1:
            raise ValueError(f"NOT function requires 1 argument, got {len(args)}")
        return f"NOT ({args[0]})"
    
    def _infer_data_type(self, expression: str) -> AllowedDataType:
        """
        Infer the data type based on the PySpark expression.
        """
        expression_lower = expression.lower()
        
        # String operations
        if any(func in expression_lower for func in ['substring', 'concat', 'upper', 'lower', 'trim', 'regexp_replace']):
            return AllowedDataType.STRING
        
        # Numeric operations
        if any(func in expression_lower for func in ['sum', '+', '-', '*', '/']):
            if '.' in expression or 'double' in expression_lower:
                return AllowedDataType.DOUBLE
            else:
                return AllowedDataType.INTEGER
        
        # Length function returns integer
        if 'length(' in expression_lower:
            return AllowedDataType.INTEGER
        
        # Boolean operations
        if any(keyword in expression_lower for keyword in ['case when', 'and', 'or', 'not', 'is null']):
            return AllowedDataType.BOOLEAN
        
        # Default to string
        return AllowedDataType.STRING 