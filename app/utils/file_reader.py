import os
from typing import Union, Dict, Any, List, Tuple
import pandas as pd
from openpyxl import load_workbook
import re
import json

class FileReader:
    def __init__(self):
        pass
        
    def clean(self, col, i):
        """Helper method to clean column names"""
        col = col.strip() if isinstance(col, str) else f"col_{i}"
        if not col:
            col = f"col_{i}"
        col = re.sub(r'[^a-zA-Z0-9]', '_', col)   # Replace non-alphanumeric with _
        col = re.sub(r'_+', '_', col)             # Collapse multiple _
        col = col.strip('_')                      # Strip trailing/leading _
        return col.lower() or f"col_{i}"          # Fallback to col_i if empty

    def standardize_column_names(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, str]]:
        """
        Standardize column names and return DataFrame with mapping dictionary.
        
        Args:
            df: DataFrame with original column names
            
        Returns:
            Tuple containing:
                - DataFrame with cleaned column names
                - Dictionary mapping cleaned names to original names
        """
        original_columns = df.columns.tolist()
        cleaned_columns = []
        column_mapping = {}
        
        for i, col in enumerate(original_columns):
            cleaned_col = self.clean(col, i)
            
            # Handle duplicates by appending number
            counter = 1
            original_cleaned = cleaned_col
            while cleaned_col in cleaned_columns:
                cleaned_col = f"{original_cleaned}_{counter}"
                counter += 1
                
            cleaned_columns.append(cleaned_col)
            column_mapping[cleaned_col] = col
        
        # Update DataFrame columns
        df_cleaned = df.copy()
        df_cleaned.columns = cleaned_columns
        
        # Remove duplicate columns if any
        df_cleaned = df_cleaned.loc[:, ~df_cleaned.columns.duplicated()]
        
        #print(f"🧹 Cleaned column names: {df_cleaned.columns.tolist()}")
        #print(f"📋 Column mapping: {column_mapping}")
        
        return df_cleaned, column_mapping

    def read_csv_with_pandas(self, file_path: str, header_index: int, headers: List[str], skip_rows: List[int] = None, delimiter: str = None):
        """
        Read CSV file with pandas, starting from header index and skipping specific repeated header rows.
        Enhanced with robust error handling for malformed CSV files.
        
        Args:
            file_path: Path to the CSV file
            header_index: Index of the header row
            headers: List of header column names
            skip_rows: List of row indices to skip (0-based)
            delimiter: Delimiter to use (if None, will try to auto-detect)
        """
        # Try multiple approaches to read the CSV file
        approaches = [
            # Approach 1: Standard read
            lambda: self._read_csv_standard(file_path, delimiter),
            # Approach 2: Report-style CSV reader (for files with metadata at top)
            lambda: self._read_csv_report_style(file_path, delimiter or ','),
            # Approach 3: Read with error handling
            lambda: self._read_csv_with_error_handling(file_path, delimiter),
            # Approach 4: Auto-detect delimiter if not provided
            lambda: self._read_csv_with_auto_delimiter(file_path),
            # Approach 5: Line-by-line reading for severely malformed files
            lambda: self._read_csv_line_by_line_basic(file_path, delimiter or ','),
        ]
        
        df = None
        last_error = None
        
        for i, approach in enumerate(approaches, 1):
            try:
                print(f"[INFO] Trying CSV reading approach {i} for {file_path}")
                df = approach()
                print(f"[INFO] Successfully read CSV with approach {i}: shape {df.shape}")
                break
            except Exception as e:
                print(f"[WARNING] CSV reading approach {i} failed: {str(e)}")
                last_error = e
                continue
        
        if df is None:
            print(f"[ERROR] All CSV reading approaches failed for {file_path}")
            raise last_error or Exception("Failed to read CSV file")
        
        # Get data rows starting from after the header row
        data_rows = []
        for i, row in df.iterrows():
            if i <= header_index:  # Skip header row and rows before it
                continue
            if skip_rows and i in skip_rows:  # Skip specific repeated header rows
                continue
            data_rows.append(row.tolist())
        
        # Create DataFrame with the filtered data
        if data_rows:
            result_df = pd.DataFrame(data_rows, columns=headers)
            return result_df.reset_index(drop=True)
        else:
            # Return empty DataFrame with correct columns
            return pd.DataFrame(columns=headers)

    def read_excel_with_openpyxl(self, file_path: str, header_index: int, headers: List[str], skip_rows: List[int] = None):
        """
        Read Excel file with openpyxl, starting from header index and skipping specific repeated header rows.
        
        Args:
            file_path: Path to the Excel file
            header_index: Index of the header row
            headers: List of header column names
            skip_rows: List of row indices to skip (0-based)
        """
        try:
            wb = load_workbook(file_path, read_only=True, data_only=True)
            ws = wb.active
            rows = list(ws.iter_rows(values_only=True))
            
            # Get data rows starting from after the header row
            data_rows = []
            for i, row in enumerate(rows):
                if i <= header_index:  # Skip header row and rows before it
                    continue
                if skip_rows and i in skip_rows:  # Skip specific repeated header rows
                    continue
                data_rows.append(row)
                
            # Create DataFrame with the filtered data
            if data_rows:
                return pd.DataFrame(data_rows, columns=headers)
            else:
                # Return empty DataFrame with correct columns
                return pd.DataFrame(columns=headers)
                
        except Exception:
            # Fallback to pandas
            df = pd.read_excel(file_path, header=None, dtype=str)
            
            # Get data rows starting from after the header row
            data_rows = []
            for i, row in df.iterrows():
                if i <= header_index:  # Skip header row and rows before it
                    continue
                if skip_rows and i in skip_rows:  # Skip specific repeated header rows
                    continue
                data_rows.append(row.tolist())
                
            # Create DataFrame with the filtered data
            if data_rows:
                return pd.DataFrame(data_rows, columns=headers)
            else:
                # Return empty DataFrame with correct columns
                return pd.DataFrame(columns=headers)

    def _read_csv_line_by_line_basic(self, file_path: str, delimiter: str = ','):
        """
        Read CSV line by line to handle inconsistent column counts.
        This is the most robust approach for severely malformed CSV files.
        """
        import csv
        
        rows = []
        max_cols = 0
        
        try:
            with open(file_path, 'r', encoding='utf-8-sig') as f:
                csv_reader = csv.reader(f, delimiter=delimiter)
                
                for i, row in enumerate(csv_reader):
                    if i == 0:
                        max_cols = len(row)
                    else:
                        # Pad or trim rows to match expected column count
                        if len(row) > max_cols:
                            row = row[:max_cols]  # Trim extra columns
                        elif len(row) < max_cols:
                            row = row + [''] * (max_cols - len(row))  # Pad with empty strings
                    
                    rows.append(row)
                    
                    # Limit reading to prevent memory issues
                    if i > 10000:  # Read max 10k rows
                        break
            
            if not rows:
                return pd.DataFrame()
            
            # Create DataFrame without headers initially
            df = pd.DataFrame(rows)
            print(f"[INFO] Line-by-line reading completed: {len(rows)} rows, {max_cols} columns")
            return df
            
        except Exception as e:
            print(f"[ERROR] Line-by-line reading failed: {str(e)}")
            raise
    
    def _read_csv_report_style(self, file_path: str, delimiter: str = ','):
        """
        Read report-style CSV files where actual CSV data is embedded within a larger report.
        This method tries to identify the consistent CSV section and read only that part.
        """
        import csv
        
        print(f"[INFO] Attempting report-style CSV reading for {file_path}")
        
        # First pass: analyze the file structure to find the consistent CSV section
        lines_analysis = []
        with open(file_path, 'r', encoding='utf-8-sig') as f:
            csv_reader = csv.reader(f, delimiter=delimiter)
            for i, row in enumerate(csv_reader):
                lines_analysis.append({
                    'line_num': i,
                    'col_count': len(row),
                    'row': row
                })
                # Analyze first 100 lines to find pattern
                if i > 100:
                    break
        
        # Find the most common column count (this should be our CSV data)
        col_counts = [line['col_count'] for line in lines_analysis]
        col_count_freq = {}
        for count in col_counts:
            col_count_freq[count] = col_count_freq.get(count, 0) + 1
        
        # Find the column count that appears most frequently
        most_common_col_count = max(col_count_freq.items(), key=lambda x: x[1])[0]
        
        # Find the first line that has this column count (this is likely our header)
        csv_start_line = None
        for line in lines_analysis:
            if line['col_count'] == most_common_col_count:
                csv_start_line = line['line_num']
                break
        
        if csv_start_line is None:
            raise Exception("Could not identify CSV section in report file")
        
        print(f"[INFO] Detected CSV section starting at line {csv_start_line} with {most_common_col_count} columns")
        
        # Second pass: read only the consistent CSV section
        rows = []
        with open(file_path, 'r', encoding='utf-8-sig') as f:
            csv_reader = csv.reader(f, delimiter=delimiter)
            for i, row in enumerate(csv_reader):
                # Skip lines before the CSV section
                if i < csv_start_line:
                    continue
                
                # Only include rows with the expected column count
                if len(row) == most_common_col_count:
                    rows.append(row)
                elif len(row) < most_common_col_count:
                    # Pad shorter rows
                    padded_row = row + [''] * (most_common_col_count - len(row))
                    rows.append(padded_row)
                elif len(row) > most_common_col_count:
                    # Trim longer rows
                    trimmed_row = row[:most_common_col_count]
                    rows.append(trimmed_row)
                else:
                    # Skip rows that don't match our expected format
                    print(f"[DEBUG] Skipping line {i} with {len(row)} columns (expected {most_common_col_count})")
                    continue
                
                # Limit reading to prevent memory issues
                if len(rows) > 50000:  # Read max 50k rows
                    break
        
        if not rows:
            raise Exception("No data rows found in CSV section")
        
        # Create DataFrame
        df = pd.DataFrame(rows)
        print(f"[INFO] Report-style reading completed: {len(rows)} rows, {most_common_col_count} columns")
        print(f"[INFO] CSV section detected starting from line {csv_start_line}")
        
        return df

    def _read_csv_standard(self, file_path: str, delimiter: str = None):
        """Standard CSV reading approach."""
        kwargs = {'header': None, 'dtype': str}
        if delimiter:
            kwargs['delimiter'] = delimiter
        return pd.read_csv(file_path, **kwargs)
    
    def _read_csv_with_error_handling(self, file_path: str, delimiter: str = None):
        """
        Read CSV with error handling for malformed files.
        This is a fallback for cases where standard pandas read fails.
        """
        import csv
        
        print(f"[INFO] Attempting error-handling CSV reading for {file_path}")
        
        rows = []
        max_cols = 0
        
        try:
            with open(file_path, 'r', encoding='utf-8-sig') as f:
                csv_reader = csv.reader(f, delimiter=delimiter)
                
                for i, row in enumerate(csv_reader):
                    if i == 0:
                        max_cols = len(row)
                    else:
                        # Pad or trim rows to match expected column count
                        if len(row) > max_cols:
                            row = row[:max_cols]  # Trim extra columns
                        elif len(row) < max_cols:
                            row = row + [''] * (max_cols - len(row))  # Pad with empty strings
                    
                    rows.append(row)
                    
                    # Limit reading to prevent memory issues
                    if i > 10000:  # Read max 10k rows
                        break
            
            if not rows:
                return pd.DataFrame()
            
            # Create DataFrame without headers initially
            df = pd.DataFrame(rows)
            print(f"[INFO] Error-handling reading completed: {len(rows)} rows, {max_cols} columns")
            return df
            
        except Exception as e:
            print(f"[ERROR] Error-handling CSV reading failed: {str(e)}")
            raise

    def _read_csv_with_auto_delimiter(self, file_path: str):
        """
        Attempt to auto-detect delimiter for CSV files.
        This is a fallback for cases where standard pandas read fails.
        """
        import csv
        
        print(f"[INFO] Attempting auto-delimiter CSV reading for {file_path}")
        
        # Try common delimiters
        common_delimiters = [',', ';', '\t', '|']
        for delimiter in common_delimiters:
            try:
                df = pd.read_csv(file_path, delimiter=delimiter, header=None, dtype=str)
                print(f"[INFO] Successfully read CSV with auto-detected delimiter '{delimiter}'")
                return df
            except Exception:
                continue
        
        raise Exception("Could not auto-detect delimiter for CSV file")

    
    #TODO: This read function attemps to find delimiter, file style etc from raw data. Better to have these information stored in config and use it
    #TODO: Store the delimiter, file style in config when header/schema detection is done  and use it rather than trying to detect it every time
    def read_from_identified_headers(self, file_path: str, header_info: Union[Dict[str, Any], List[Dict[str, Any]]], output_path: str) -> str:
        ext = os.path.splitext(file_path)[1].lower()
        result = {}

        if isinstance(header_info, dict):
            header_info = [header_info]

        for i, info in enumerate(header_info):
            # Extract header information from the new file_read_configuration structure
            if 'file_read_configuration' in info:
                # New structure
                file_config = info['file_read_configuration']
                table_data = file_config['table_data'][0] if file_config['table_data'] else {}
                idx = table_data.get('header_row_offset', {}).get('row', 0)
                headers = [header['name'] for header in table_data.get('header', [])]
            else:
                # Legacy structure (fallback)
                idx = info.get('header_row_index', 0)
                headers = info.get('headers_columns', [])
            
            # Get repeated headers information
            repeated_headers = info.get('repeated_headers', {})
            skip_rows = []
            
            if repeated_headers.get('has_repeated_headers', False):
                skip_rows = repeated_headers.get('repeated_header_indices', [])
                print(f"⚠️ Skipping repeated header rows: {skip_rows}")

            # Read file based on extension
            if ext == '.csv':
                # Try multiple approaches to read the CSV file
                approaches = [
                    # Approach 1: Standard read
                    lambda: self.read_csv_with_pandas(file_path, idx, headers, skip_rows),
                    # Approach 2: Report-style CSV reader (for files with metadata at top)
                    lambda: self._read_csv_report_style(file_path, headers[0] if headers else None), # Attempt to use first header as delimiter if available
                    # Approach 3: Read with error handling
                    lambda: self._read_csv_with_error_handling(file_path, headers[0] if headers else None),
                    # Approach 4: Auto-detect delimiter if not provided
                    lambda: self._read_csv_with_auto_delimiter(file_path),
                    # Approach 5: Line-by-line reading for severely malformed files
                    lambda: self._read_csv_line_by_line_basic(file_path, headers[0] if headers else None),
                ]
                for approach in approaches:
                    try:
                        df = approach()
                        break # Break if successful
                    except Exception as e:
                        print(f"[DEBUG] Approach failed: {e}")
                        continue
                else: # If no approach succeeded
                    raise ValueError(f"Could not read CSV file with provided approaches: {file_path}")

            elif ext in ['.xlsx', '.xls']:
                df = self.read_excel_with_openpyxl(file_path, idx, headers, skip_rows)
            else:
                raise ValueError(f"Unsupported file type: {ext}")

            # Standardize column names
            df_cleaned, column_mapping = self.standardize_column_names(df)
            
            # Use provided output_path
            tmp_file_path = output_path
            
            # Ensure directory exists
            os.makedirs(os.path.dirname(tmp_file_path), exist_ok=True)
            df_cleaned.to_csv(tmp_file_path, index=False)
            
            print(f"✅ File saved to: {tmp_file_path}")
            print(f"📊 Total rows after processing: {len(df_cleaned)}")
            print(f"📋 Columns: {list(df_cleaned.columns)}")

            # Create JSON-like structure
            result = {
                'file_path': tmp_file_path,
                'column_mapping': column_mapping,
                'segment_id': f'segment_{idx}',
                'header_row_index': idx,
                'total_columns': len(df_cleaned.columns),
                'skipped_repeated_headers': skip_rows,
                'total_rows_after_skipping': len(df_cleaned)
            }

            print("Result dictionary :", json.dumps(result, indent=2))
        # Clean up tmp folder
        return json.dumps(result, indent=2)
