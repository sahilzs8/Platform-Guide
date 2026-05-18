import os
from typing import Union, Dict, Any, List, Tuple
import pandas as pd
from openpyxl import load_workbook
import re
import json

def standardize_column_names(df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, str]]:
    """
    Standardize column names and return DataFrame with mapping dictionary.
    
    Args:
        df: DataFrame with original column names
        
    Returns:
        Tuple containing:
            - DataFrame with cleaned column names
            - Dictionary mapping cleaned names to original names
    """
    def clean(col, i):
        col = col.strip() if isinstance(col, str) else f"col_{i}"
        if not col:
            col = f"col_{i}"
        col = re.sub(r'[^a-zA-Z0-9]', '_', col)  
        col = re.sub(r'_+', '_', col)            
        col = col.strip('_')                     
        return col.lower() or f"col_{i}"         

    original_columns = df.columns.tolist()
    cleaned_columns = []
    column_mapping = {}
    
    for i, col in enumerate(original_columns):
        cleaned_col = clean(col, i)
        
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

def read_csv_with_pandas(file_path: str, header_index: int, headers: List[str], skip_rows: List[int] = None, delimiter: str = None):
    """
    Read CSV file with pandas, starting from header index and skipping specific repeated header rows.
    
    Args:
        file_path: Path to the CSV file
        header_index: Index of the header row
        headers: List of header column names
        skip_rows: List of row indices to skip (0-based)
        delimiter: CSV delimiter (optional, will auto-detect if None)
    """
    # Auto-detect delimiter if not provided
    if delimiter is None:
        import csv
        with open(file_path, 'r', encoding='utf-8-sig') as f:
            sample = f.read(4096)
            sniffer = csv.Sniffer()
            try:
                delimiter = sniffer.sniff(sample).delimiter
            except:
                delimiter = ','
    
    # Read the entire file first
    df = pd.read_csv(file_path, header=None, dtype=str, delimiter=delimiter,skiprows=header_index)
    
    # Get data rows starting from after the header row
    data_rows = []
    row_num = header_index   # Start from the row after the header
    for i, row in df.iterrows():
        if skip_rows and (row_num ) in skip_rows:  # Skip specific repeated header rows
            continue
        
        # Ensure row has same number of columns as header
        row_data = row.tolist()
        while len(row_data) < len(headers):
            row_data.append(None)  # Pad with None if row has fewer columns
        if len(row_data) > len(headers):
            row_data = row_data[:len(headers)]  # Truncate if row has more columns
        
        data_rows.append(row_data)
        row_num += 1  # Increment row number
    
    # Create DataFrame with the filtered data
    if data_rows:
        result_df = pd.DataFrame(data_rows, columns=headers)
        return result_df.reset_index(drop=True)
    else:
        # Return empty DataFrame with correct columns
        return pd.DataFrame(columns=headers)

def read_excel_with_openpyxl(file_path: str, header_index: int, headers: List[str], skip_rows: List[int] = None):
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
            
            # Ensure row has same number of columns as header
            row_data = list(row)
            while len(row_data) < len(headers):
                row_data.append(None)  # Pad with None if row has fewer columns
            if len(row_data) > len(headers):
                row_data = row_data[:len(headers)]  # Truncate if row has more columns
            
            data_rows.append(row_data)
            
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
            
            # Ensure row has same number of columns as header
            row_data = row.tolist()
            while len(row_data) < len(headers):
                row_data.append(None)  # Pad with None if row has fewer columns
            if len(row_data) > len(headers):
                row_data = row_data[:len(headers)]  # Truncate if row has more columns
            
            data_rows.append(row_data)
            
        # Create DataFrame with the filtered data
        if data_rows:
            return pd.DataFrame(data_rows, columns=headers)
        else:
            # Return empty DataFrame with correct columns
            return pd.DataFrame(columns=headers)

def read_from_identified_headers(file_path: str, header_info: Union[Dict[str, Any], List[Dict[str, Any]]]) -> str:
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
            df = read_csv_with_pandas(file_path, idx, headers, skip_rows)
        elif ext in ['.xlsx', '.xls']:
            df = read_excel_with_openpyxl(file_path, idx, headers, skip_rows)
        else:
            raise ValueError(f"Unsupported file type: {ext}")

        # Standardize column names
        df_cleaned, column_mapping = standardize_column_names(df)
        
        # Save to tmp folder
        tmp_file_path = f"./tmp/segment_{idx}.csv"
        os.makedirs("tmp", exist_ok=True)  # Create tmp folder if it doesn't exist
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

if __name__ == "__main__":

    file_path = "/Users/saiyajin/Documents/Saiyan/Files/MVP Test File  Header.csv"

    header_config = {
                    "header_row_index": 17,
                    "headers_columns": [
                    "SR No.",
                    "Bank Id",
                    "Bank Name",
                    "TPSL Transaction Id",
                    "SM Transaction Id",
                    "Bank Transaction Id",
                    "Total Amount",
                    "Charges",
                    "Service Tax",
                    "Net Amount",
                    "Transaction Date",
                    "Transaction Time",
                    "Payment Date",
                    "SRC ITC",
                    "Payment Mode"
                    ],
                    "repeated_headers": {
                    "has_repeated_headers": True,
                    "repeated_header_indices": [24, 30],
                    "total_repeated_rows": 2,
                    "data_quality_warning": "Exact duplicate header detected at rows 24 and 30 - data quality review recommended"
                    }
                    }
    output_files = read_from_identified_headers(file_path, header_config)
    
    # for segment, info in output_files.items():
    #     print(f"{segment} saved at: {info['file_path']}")
    #     print(f"Column mapping: {info['column_mapping']}")
    #     print(f"Cleaned columns: {info['cleaned_columns']}")
    #     print("---")
        
        
        