from app.etl.extractor.reader.fileReader.ExcelFileReader import ExcelFileReader
from app.etl.extractor.reader.Reader import registerFileReader
import openpyxl
from app.etl.extractor.plugins.Plugin import Plugin
from app.etl.extractor.utils.utils import check_substring


@registerFileReader(key="xlsx")
class XLSXFileReader(ExcelFileReader):
    def read_file(self)->Plugin:
        
        try:
            configured_sheets = self.config["sheets"] if "sheets" in self.config.keys() else None
            dynamic_sheets = self.config["dynamic_sheets"] if "dynamic_sheets" in self.config.keys() else None
            print(" ----------------> Reading the xlsx file  <-----------")
            workbook = openpyxl.load_workbook(self.file_path,read_only=False, data_only=True) 
            print(" -----------------> Reading the xlsx file completed <------------")
            if dynamic_sheets is not None:
                for sheet_config in dynamic_sheets:
                    skiprows = (
                        int(self.config["skipFirstRows"][sheet_config["schema"]])
                        if "skipFirstRows" in self.config.keys()
                        and sheet_config["schema"]
                        in self.config["skipFirstRows"].keys()
                        else None
                    )
                    read_cell_value_within_file = (
                        self.config["read_cell_value_within_file"][sheet_config["schema"]]
                        if "read_cell_value_within_file" in self.config.keys()
                        and sheet_config["schema"] in self.config["read_cell_value_within_file"].keys()
                        else None
                    )
                    read_cell_value = (
                        self.config["read_cell_value"][sheet_config["schema"]]
                        if "read_cell_value" in self.config.keys()
                        and sheet_config["schema"] in self.config["read_cell_value"].keys()
                        else None
                    )
                    for sheet in workbook.sheetnames:
                        if check_substring(
                            sheet,
                            sheet_config["value"],
                            sheet_config["type"],
                            sheet_config["case_sensitive"]
                        ):
                            print(" --------> Processing the sheet : ",sheet)
                            if read_cell_value : 
                                df_1 =  self.cell_value_to_df(sheet,workbook[sheet],read_cell_value)
                            else: 
                                df_1  = self.read_sheet(sheet,workbook[sheet],skiprows,read_cell_value_within_file)
                            df_2 = self.plugin.file_dic.get(sheet_config["schema"],None)
                            if df_2 is None:
                                self.plugin.file_dic[sheet_config["schema"]] = df_1
                            else:
                                self.plugin.file_dic[sheet_config["schema"]] = self.check_dynamic_headers(df_1,df_2)
                return self.plugin
            if configured_sheets is None:
                #get the active sheet
                sheet_name = workbook.sheetnames[0]
                print(" --------> Processing the sheet : ",sheet_name)
                skip_rows = (
                    self.config["skipFirstRows"]
                    if "skipFirstRows" in self.config.keys()
                    else None
                )
                read_cell_value_within_file = (
                    self.config["read_cell_value_within_file"]
                    if "read_cell_value_within_file" in self.config.keys()
                    else None
                )
                read_cell_value = (
                    self.config["read_cell_value"]
                    if "read_cell_value" in self.config.keys()
                    else None
                )
                merged_cells = (
                    self.config["merged_cells"][sheet]
                    if "merged_cells" in self.config.keys()
                    and sheet in self.config["merged_cells"].keys()
                    else None
                )
                if read_cell_value : self.plugin.file_dic[self.config['file_upload_type']] =  self.cell_value_to_df(sheet_name,workbook[sheet_name],read_cell_value)
                else: self.plugin.file_dic[self.config['file_upload_type']]  = self.read_sheet(sheet_name,workbook[sheet_name],skip_rows,read_cell_value_within_file,merged_cells)
                return self.plugin
            for sheet in workbook.sheetnames:
                if sheet  not in configured_sheets: 
                    print(" --------> Skipping the sheet(not configured) : ",sheet)
                    continue 
                print(" --------> Processing the sheet : ",sheet) 
                skip_rows = (
                    self.config["skipFirstRows"][sheet]
                    if "skipFirstRows" in self.config.keys()
                    and sheet in self.config["skipFirstRows"].keys()
                    else None
                )
                read_cell_value = (
                    self.config["read_cell_value"][sheet]
                    if "read_cell_value" in self.config.keys()
                    and sheet in self.config["read_cell_value"].keys()
                    else None
                )
                merged_cells = (
                    self.config["merged_cells"][sheet]
                    if "merged_cells" in self.config.keys()
                    and sheet in self.config["merged_cells"].keys()
                    else True
                )
                print("merged cells ----->",merged_cells)
                read_cell_value_within_file = (
                    self.config["read_cell_value_within_file"][sheet]
                    if "read_cell_value_within_file" in self.config.keys()
                    and sheet in self.config["read_cell_value_within_file"].keys()
                    else None
                )
                if read_cell_value : self.plugin.file_dic[sheet] = self.cell_value_to_df(sheet,workbook[sheet],read_cell_value)
                else: 
                    df = self.read_sheet(sheet,workbook[sheet],skip_rows,read_cell_value_within_file,merged_cells)
                    self.plugin.file_dic[sheet] = df
            return self.plugin
        except Exception as e:
            print(f"Error: error in reading xlsx file:{e}")
            raise e 

    def cell_value_to_df(self,sheet_name,sheet_obj,read_cell_value):
        cell_value_dic = {}
        for cells in read_cell_value:
            print(sheet_obj.cell(cells["row"], cells["col"]))
            cell_value_dic[cells["column_name"]] = [
                sheet_obj.cell(cells["row"], cells["col"]).value
            ]
        print("Extracted cell value ---->",cell_value_dic)
        return self.plugin.from_dictionary_to_df(cell_value_dic)

    def read_sheet(self,sheet_name,sheet_object,skip_rows = None,read_cell_value_within_file=None,merged_cells=True):
        status = False 
        try:
            for merged_cell in list(sheet_object.merged_cells):
                sheet_object.unmerge_cells(str(merged_cell))
                self.fill_merged_cell(sheet_object, str(merged_cell))
                status = True

        except Exception as e:
            status = False
            print(f"Error while unmerging cells: {e}")
        
        if not merged_cells:
            status = False
        
        if read_cell_value_within_file:
            column_data = []
            for item in read_cell_value_within_file:
                cell_value = sheet_object.cell(
                    int(item["row"]) + 1,
                    int(item["col"]) + 1,
                ).value
                column_data.append((item["column_name"], cell_value))
                if skip_rows is None: skip_rows = 0
                skip_rows += int(item["excel_skiprows"])
        data = sheet_object.values
        df = self.plugin.from_dictionary_to_df(data)
        
        if skip_rows is not None: df = self.plugin.skip_rows(df,skip_rows)
        df = self.plugin.dropna(df,axis=1,how='all')
        df = self.plugin.dropna(df,axis=0,how='all')
        
        if not status:
            column = self.plugin.get_row(df,0) 
            df = self.plugin.set_columns(df,column)
        df = self.plugin.skip_rows(df,1)
        if self.plugin.len(df) <= 1:
            if self.plugin.len(df) == 0:
                if status: 
                    columns = self.plugin.get_columns(df)
                    columns = self.plugin.clear_header_value(columns)
                    df = self.plugin.set_columns(df,columns)
                return df
            
            columns  = column = self.plugin.get_row(df,0) 
            if status:
                columns = self.plugin.clear_header_value(columns)
                df = self.plugin.set_columns(df,columns)
                df = self.plugin.skip_rows(df,1)
            return df
        
        if status:
            column = self.plugin.get_row(df,0) 
            df = self.plugin.skip_rows(df,1)
            df = self.plugin.set_columns(df,column)
            df = self.plugin.remove_matching_rows(df)
        if read_cell_value_within_file:
            for col_name, cell_val in column_data: 
                df = self.plugin.add_column(df, col_name, cell_val)
        return df


    def fill_merged_cell(self, sheet, cell_range):
        merged = sheet[cell_range]
        value = merged[0][0].value
        for row in merged:
            for cell in row:
                cell.value = value

