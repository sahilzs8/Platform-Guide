from .Plugin import Plugin, registerPlugin
import pandas as pd
import numpy as np
import re
import os
from datetime import datetime
from io import StringIO
from pathlib import Path
from ..utils.utils import clean_name, rename_duplicate_columns

@registerPlugin(key="pandas")
class PandasPlugin(Plugin):
    def __init__(self):
        self.file_dic = {}
        self.plugin_name  = "pandas"
        
    def get_columns(self,df):
        return df.columns

    def set_columns(self,df,columns):
        df.columns = columns
        return df

    def astype(self,df,object):
        return df.astype(object)

    def apply_function(self,df,function):
        print(df,function)
        return df.applymap(function)
    
    def filter_with_function(self,df,function):
        return df[df.apply(function)]

    def read_csv(self,file_io,sep,nrows=None,skiprows=None,encoding=None):
        print(sep,nrows,skiprows,encoding)
        read_args = {
            "dtype": str,  # Enforce all columns as strings
        }
        if sep : read_args['sep'] = sep 
        if skiprows: read_args['skiprows'] = skiprows 
        if encoding : read_args['encoding'] = encoding

        # Specific handling for header and index_col based on `nrows`
        if nrows: 
            read_args['nrows'] = nrows
            read_args.update({"index_col": False, "header": None,"on_bad_lines": "skip"})

        # Read the CSV file
        df = pd.read_csv(file_io, **read_args)
        
        # Remove any UNNAMED_ columns that might have been created by pandas
        if not df.empty:
            unnamed_columns = [col for col in df.columns if str(col).lower().startswith('unnamed_')]
            if unnamed_columns:
                print(f"Removing UNNAMED_ columns created by pandas: {unnamed_columns}")
                df = df.drop(columns=unnamed_columns)
                print(f"DataFrame shape after removing UNNAMED_ columns: {df.shape}")
        
        return df

    def remove_matching_rows(self,df):
        
        headers = df.columns
        new_headers = list(headers)
        # Create a mask to identify rows to be removed
        mask = (df == headers).any(axis=1)
        
        df_2 = df[mask]

        for i in range(len(df_2)):
            temp = df_2.iloc[i]
            for j in range(len(headers)):
                check = False
                for k in ["unknown", "", "nan", "unnamed"]:
                    if k in headers:
                        check = True
                        break

                if not check and headers[j] != temp[j]:
                    new_headers[j] += "_" + temp[j]
        
        # Keep only the rows where no values match their corresponding header
        df = df[~mask]
        
        df.columns = self.clear_header_value(new_headers)
        print("checkpoint")
        print(df)
        print(df_2)
        # Reset index and re-align data
        df.reset_index(drop=True, inplace=True)
        return df
    
    def clear_header_value(self, header):
        pattern = r"[()\[\]/\\\n].*"
        return [re.sub(pattern, "", str(s)) for s in header]
    
    def split_file(self,df,config):
        """
        Splits a DataFrame based on the provided config.

        Config should contain:
        - start_with (keyword or index): Defines where the split starts.
        - end_with (keyword or index): Defines where the split ends.
        - name: Name of the split partition.
        - header (optional): The index or keyword for header row.
        - start_skip (optional): Number of rows to skip from the top after the split.
        - end_skip (optional): Number of rows to skip from the bottom after the split.
        """
        # Add null check for config
        if not config:
            print("Warning: split_file called with None or empty config")
            return {}
            
        split_df = {}
        df.reset_index(drop=True, inplace=True)
        for i, item in enumerate(config):  # Use `enumerate` for cleaner iteration
            # Validate required keys in the config
            if "start_with" not in item:
                raise ValueError(
                    f"'start_with' key must be present in the split file config: {item}"
                )
            if "name" not in item:
                raise ValueError(f"Split partition must have a name: {item}")

            # Determine the split start index
            if "index" in item["start_with"]:
                split_index = int(item["start_with"]["index"])
            elif "keyword" in item["start_with"]:
                split_index = self.find_by_keyword_top_down(
                    df, item["start_with"]["keyword"]
                )
            else:
                raise ValueError(
                    f"Invalid attribute in 'start_with': {item['start_with']}"
                )

            split_df[item["name"]] = df[split_index:]
            split_df[item["name"]].reset_index(drop=True, inplace=True)

            # If 'end_with' is not provided and this is not the last item, raise an error
            if "end_with" not in item and i < len(config) - 1:
                raise ValueError(f"The 'end_with' key is not provided in item: {item}")

            # Determine the split end index if 'end_with' is provided
            if "end_with" in item:
                if "index" in item["end_with"]:
                    end_index = int(item["end_with"]["index"])
                elif "keyword" in item["end_with"]:
                    end_index = self.find_by_keyword_bottom_up(
                        split_df[item["name"]], item["end_with"]["keyword"]
                    )
                else:
                    raise ValueError(
                        f"Invalid attribute in 'end_with': {item['end_with']}"
                    )

                # Slice the DataFrame to exclude the part after 'end_with'
                split_df[item["name"]] = split_df[item["name"]][:end_index]
                split_df[item["name"]].reset_index(drop=True, inplace=True)

            # Apply 'start_skip' if available
            if "start_skip" in item and len(split_df[item["name"]]) >= int(
                item["start_skip"]
            ):
                split_df[item["name"]] = split_df[item["name"]][
                    int(item["start_skip"]) :
                ]
                split_df[item["name"]].reset_index(drop=True, inplace=True)
            # Apply 'end_skip' if available
            if "end_skip" in item and len(split_df[item["name"]]) >= int(
                item["end_skip"]
            ):
                split_df[item["name"]] = split_df[item["name"]][
                    : -int(item["end_skip"])
                ]
                split_df[item["name"]].reset_index(drop=True, inplace=True)

            # Apply 'header' if available
            if "header" in item:
                if "index" in item["header"]:
                    header_index = int(item["header"]["index"])
                elif "keyword" in item["header"]:
                    header_index = self.find_by_keyword_top_down(
                        df, item["header"]["keyword"]
                    )
                else:
                    raise ValueError(f"Invalid attribute in 'header': {item['header']}")

                # Set the header row as the DataFrame columns
                if header_index == -1:
                    split_df[item["name"]].columns = df.columns
                
                else:
                    split_df[item["name"]].columns = df.iloc[header_index]

                print("split header",df.columns)
                
            else:
                # Default to using the first row as headers
                if len(split_df[item["name"]]) >= 1:
                    split_df[item["name"]].columns = split_df[item["name"]].iloc[0]
                    split_df[item["name"]] = split_df[item["name"]].iloc[1:]
            split_df[item["name"]].reset_index(drop=True, inplace=True)
            print(len(df))
        return split_df
    
    def find_by_keyword_top_down(self, df, keyword):
        """
        Find the index of the first row that contains the keyword in any column.
        """
        keyword = re.escape(keyword)  # Escape special characters in the keyword
        print("finding the keyword", keyword)
        keyword_index = df[
            df.apply(
                lambda row: row.astype(str)
                .str.lower()
                .str.contains(keyword.lower(), regex=True)
                .any(),
                axis=1,
            )
        ]
        if len(keyword_index) == 0:
            return 0
        keyword_index = keyword_index.index[0]
        print("found the keyword", keyword_index)
        return keyword_index
    
    def find_by_keyword_bottom_up(self, df, keyword):
        """
        Find the index of the last row that contains the keyword in any column.
        """
        keyword = re.escape(keyword)  # Escape special characters in the keyword
        keyword_index = df[
            df.apply(
                lambda row: row.astype(str)
                .str.lower()
                .str.contains(keyword.lower(), regex=True)
                .any(),
                axis=1,
            )
        ]
        if len(keyword_index) == 0:
            return 0
        keyword_index = keyword_index.index[-1]
        print("found the keyword", keyword_index)
        return keyword_index
    
    def segment_split(self,lines, config):
        """
        Extracts specified segments from a list of lines and returns them as pandas DataFrames in a dictionary.
        Args:
            lines (list): A list of strings representing the lines of the input data.
            config (dict): A dictionary containing the configuration for segment extraction.
        Returns:
            dict: A dictionary containing extracted segments as pandas DataFrames, 
                or an empty dictionary if no data is found. """

        # Add null check for config at the beginning
        if not config:
            print("Warning: segment_split called with None or empty config")
            return {}

        report_date = None
        if config.get("report_date_prefix"):
            report_date_line = lines[0].strip()
            if config["report_date_prefix"] in report_date_line:
                report_date_str = report_date_line.split(config["report_date_prefix"])[1].strip().split(',')[0]
                try:
                    print(f"Extracted report_date_str: '{report_date_str}'")
                    report_date = datetime.strptime(report_date_str, config["report_date_format"]).strftime('%Y-%m-%d')
                except ValueError as e:
                    print(f"Error parsing date: {e}")
                    report_date = None

        result = {}
        if not config or "segments" not in config:
            return result

        # Add null check for segments
        segments = config.get("segments")
        if not segments:
            return result

        for segment_config in segments:
            start_marker = segment_config.get("start_marker")
            end_marker = segment_config.get("end_marker")
            skip_last_row = segment_config.get("skip_last_row", False)
            segment_name = segment_config.get("name")
            skip_lines_after_start = segment_config.get("skip_lines_after_start")

            if not start_marker:
                continue  # Skip if start marker is not provided

            start_index = None
            end_index = None

            for i, line in enumerate(lines):
                if start_marker in line:
                    start_index = i
                if end_marker and end_marker in line:
                    end_index = i

            if start_index is not None:
                if end_index is None:
                    end_index = len(lines)

                def extract_segment(start, end, skip_lines_after_start,skip_last=False):
                    skip_lines_after_start = skip_lines_after_start + 1
                    segment_lines = lines[start+skip_lines_after_start:end]
                    segment_lines = [line.strip() for line in segment_lines if line.strip()]
                    csv_data = '\n'.join(segment_lines)
                    df = pd.read_csv(StringIO(csv_data))
                    df.dropna(axis=0, how='all', inplace=True)
                    # df.dropna(axis=1, how='all', inplace=True)
                    if skip_last and not df.empty:
                        df = df.iloc[:-1]
                    if report_date:
                        df['report_date'] = report_date
                    print(df.columns)
                    print(df.shape)
                    print(df.head())
                    return df

                result[segment_name] = extract_segment(start_index, end_index,skip_lines_after_start, skip_last_row)

        return result

    def read_excel(self,file_io):
        return pd.ExcelFile(file_io)
    
    def from_dictionary_to_df(self,data):
        return pd.DataFrame(data,dtype=str)

    def dropna(self,df,axis=0,how='all'):
        return df.dropna(axis=axis, how=how)
    
    def fillna(self,df,key):
        return df.fillna(key)
    
    def renaming_duplicate_columns(self, df):
        new_columns = []
        duplicate_column = {}
        for i in df.columns:
            to_lower_case = i.lower()
            if to_lower_case in duplicate_column:
                duplicate_column[to_lower_case] = duplicate_column[to_lower_case] + 1
                new_columns.append(i + str(duplicate_column[to_lower_case]))
            else:
                duplicate_column[to_lower_case] = 0
                new_columns.append(i)
        df.columns = new_columns
        return df

    def get_row(self,df,index):
        return df.iloc[index]

    def df_to_file(self,df,file_type,file_name):
        # Ensure the directory exists before saving the file
        directory = os.path.dirname(file_name)
        if directory and not os.path.exists(directory):
            os.makedirs(directory, exist_ok=True)
            print(f"Created directory: {directory}")
        
        if file_type == "csv":
            df.to_csv(file_name,index=False)
        elif file_type == "excel":
            df.to_excel(file_name,index=False)  
        else:
            print("This File Type is not supported",file_type)
            file_name = file_name + "." + file_type
            df.to_csv(file_name,index=False)

    def skip_rows(self,df,skip_rows):
        if len(df) >= skip_rows: return df[skip_rows:]
        return df

    def add_column(self,df,column_name,value):
        df[column_name] = value
        return df
   
    def format_column(self,df,column_name,function):    
        return df[column_name].apply(function)


    def get_cell_value(self,df,row:int,col:int):
        try:
            # Check if row and column are within bounds
            if row < 0 or row >= len(df) or col < 0 or col >= len(df.columns):
                print(f"Warning: Position ({row}, {col}) is out of bounds. DataFrame shape: {df.shape}")
                return None  # Return None for out-of-bounds positions
            
            return df.iloc[row, col]
        except Exception as e:
            print(f"Error accessing cell at position ({row}, {col}): {str(e)}")
            return None  # Return None on any error

    def parse_excel_sheet(self,workbook,sheet_name):
        df = workbook.parse(sheet_name=sheet_name,dtype=str)
        df.astype(str)
        
        # Remove any UNNAMED_ columns that might have been created by pandas
        if not df.empty:
            unnamed_columns = [col for col in df.columns if str(col).lower().startswith('unnamed_')]
            if unnamed_columns:
                print(f"Removing UNNAMED_ columns from Excel sheet: {unnamed_columns}")
                df = df.drop(columns=unnamed_columns)
                print(f"Excel DataFrame shape after removing UNNAMED_ columns: {df.shape}")
        
        return df

    def get_sheet_names(self,workbook):
        return workbook.sheet_names

    def union_df(self,df_array:list):
        return pd.concat(df_array)

    def remove_last_rows(self,df,rows):
        return df[:-rows]
    
    def remove_repeated_headers(self,df):
        header_row = df.columns.str.lower()
        repeated_headers = df[
            df.apply(
                lambda row: all(row.str.lower() == header_row),
                axis=1,
            )
        ]
        if not repeated_headers.empty:
            df = df.drop(repeated_headers.index)
        return df

    def replace(self,df,old_value,new_value,regex = False):
        return df.replace(old_value,new_value,regex=regex)
    
    def format_new_line(self,df):
        df.columns = [str(col).replace("\n", "") for col in df.columns]
        # Step 2: Convert all data to string type to allow text replacement
        df = df.astype(str)
        # Step 3: Replace newlines in each column's data with spaces
        df = df.apply(lambda col: col.str.replace('\n', ' ', regex=False))
        return df
    def is_empty(self,key):
        return self.file_dic[key].empty
    def to_dict(self,key):
        return self.file_dic[key].to_dict(orient='records')
    def len(self,df):
        return len(df)
    
    def format_column_names(self,df):
        # Configuration options for column name processing:
        # - skip_column_cleaning: True = Keep original column names (prevents UNNAMED_ columns)
        # - gentle_column_cleaning: True = Use gentle cleaning that preserves more original names
        # - Default: Use aggressive cleaning (can result in UNNAMED_ columns)
        
        if hasattr(self, 'configs') and self.configs.get('skip_column_cleaning', False):
            # Skip column cleaning - keep original column names
            print("Column cleaning skipped - preserving original column names")
            return df
        
        # Apply column cleaning as before
        columns  = [clean_name(str(i)) for i in df.columns]
        columns  = rename_duplicate_columns(columns)
        df.columns = columns
        return df
    
    def create_index_column(self,df,column_name='unique_id'):
        df[column_name] = df.index
        return df
    
    def forward_fill_column(self,df,column_name):
        print(f"DataFrame columns: {df.columns.tolist()}")
                
        # Replace empty strings and whitespaces with NaN
        df = df.applymap(lambda x: np.nan if isinstance(x, str) and x.strip() == "" else x)

        primary_column = column_name
        if primary_column:
            if primary_column not in df.columns:
                raise ValueError(f"Primary column '{primary_column}' not found in DataFrame columns.")
            
            # Forward fill only rows where primary_column is NaN
            df[primary_column] = df[primary_column].fillna(method="ffill")
            
        print("Updated DataFrame after forward fill:")
        return df
    
    def to_parquet():
        pass