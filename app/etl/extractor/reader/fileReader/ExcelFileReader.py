from app.etl.extractor.reader.Reader import FileReader,registerFileReader
from app.etl.extractor.plugins.Plugin import Plugin
from app.etl.extractor.utils.utils import check_substring,rename_duplicate_columns

@registerFileReader(key="xls")
@registerFileReader(key="excel")
@registerFileReader(key="xlsb")
class ExcelFileReader(FileReader):
    def __init__(self,file_path:str,config:dict,plugin:Plugin):
        self.config = config 
        self.file_path = file_path
        self.plugin = plugin
        
    def read_file(self)->Plugin:
        try:
            print("Reading the excel file")
            dynamic_sheets = self.config["dynamic_sheets"] if "dynamic_sheets" in self.config else None
            configured_sheets = self.config["sheets"] if "sheets" in self.config else None 
            print(" -----------------------> Reading the excel file starting <---------------------")
            workbook = self.plugin.read_excel(
                file_io = self.file_path
            )
            print(" -----------------------> Reading the excel file  completed <---------------------")
            if dynamic_sheets is not None:
                for sheet_config in dynamic_sheets:
                    skiprows = (
                        int(self.config["skipFirstRows"][sheet_config["schema"]])
                        if "skipFirstRows" in self.config.keys()
                        and sheet_config["schema"] in self.config["skipFirstRows"].keys()
                        else None
                    )
                    for sheet in self.plugin.get_sheet_names(workbook):
                        if check_substring(
                            sheet,
                            sheet_config["value"],
                            sheet_config["type"],
                            sheet_config["case_sensitive"]
                        ):
                            print(" --------> Processing the sheet : ",sheet)
                            df_1  = self.read_sheet(sheet,workbook,skiprows)
                            df_2 = self.plugin.file_dic.get(sheet_config["schema"],None)
                            if df_2 is None:
                                self.plugin.file_dic[sheet_config["schema"]] = df_1
                            else:
                                self.plugin.file_dic[sheet_config["schema"]] = self.check_dynamic_headers(df_1,df_2)
                return self.plugin
            #process each file based on the condition
            if configured_sheets is None:
                sheet_name = self.plugin.get_sheet_names(workbook)[0]
                skip_rows = (
                        int(self.config["skipFirstRows"])
                        if "skipFirstRows" in self.config.keys()
                        else None
                    )
                read_cell_value_within_file = (
                    self.config["read_cell_value_within_file"] if "read_cell_value_within_file" in self.config.keys() else None
                    )
                self.plugin.file_dic[self.config['file_upload_type']] = self.read_sheet(sheet_name,workbook,skip_rows=skip_rows,read_cell_value_within_file=read_cell_value_within_file)
                return self.plugin
            #do the rest and complete the process
            for sheet in self.plugin.get_sheet_names(workbook):
                if sheet not in configured_sheets: continue
                skip_rows = (
                        int(self.config["skipFirstRows"])
                        if "skipFirstRows" in self.config.keys()
                        else None
                    )
                self.plugin.file_dic[sheet] = self.read_sheet(sheet,workbook,skip_rows=skip_rows)

            return self.plugin
        except Exception as e:
            print(f"Error:return self.pluginerror in reading excel file:{e}")
            raise e
    def read_sheet(self,sheet_name,workbook,skip_rows=None,read_cell_value_within_file=None):
        """  Merged cells are not supported  in primitive xls,xlsx  files """
        df = self.plugin.parse_excel_sheet(workbook,sheet_name)
        if read_cell_value_within_file:
            column_data = []
            try:
                for item in read_cell_value_within_file:
                    row = int(item["row"])
                    col = int(item["col"])

                    cell_value = df.iloc[row, col]
                    column_data.append((item["column_name"], cell_value))
                    print(f"Extracted Cell Value: {cell_value}")
                    print("after adding column",df)
            except IndexError:
                print(f"Error: Row {row} or Column {col} is out of range in the sheet {sheet_name}.")
            except Exception as e:
                print(f"Error reading cell value: {e}")

        if skip_rows is not None:
            df = self.plugin.skip_rows(df,int(skip_rows))
            columns  = self.plugin.get_row(df,0)
            df = self.plugin.set_columns(df,columns)
            df = self.plugin.skip_rows(df,1)
        
        if read_cell_value_within_file:
            for col_name, cell_val in column_data: 
                df = self.plugin.add_column(df, col_name, cell_val)
            
        return df

    def check_dynamic_headers(self,df_1,df_2):
        # Check if column cleaning should be skipped
        if hasattr(self, 'config') and self.config.get('skip_column_cleaning', False):
            print("Column cleaning skipped in ExcelFileReader - preserving original column names")
        else:
            df_1 = self.plugin.format_column_names(df_1)
            df_2 = self.plugin.format_column_names(df_2)
        df_1_columns = self.plugin.get_columns(df_1)
        df_2_columns = self.plugin.get_columns(df_2) 
        df_1_columns = rename_duplicate_columns(df_1_columns)
        df_2_columns = rename_duplicate_columns(df_2_columns) 
        if len(df_1_columns) >= len(df_2_columns):
            if not all(item in df_1_columns for item in df_2_columns):
                validation_of_headers = set(df_1_columns) - set(df_2_columns)
                raise ValueError("---- Dynamic sheet has missing headers ----")
        else:
            if not all(item in df_2_columns for item in df_1_columns):
                validation_of_headers = set(df_2_columns) - set(df_1_columns)
                raise ValueError("---- Dynamic sheet has missing headers ----")
        df_1 = self.plugin.set_columns(df_1,df_1_columns)
        df_2 = self.plugin.set_columns(df_2,df_2_columns)
        return self.plugin.union_df([df_1,df_2])

        

        

