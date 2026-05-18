from ...plugins.Plugin import Plugin
from ..Reader import FileReader, registerFileReader
import csv


class TextFileReader(FileReader):
    def __init__(self,file_path,config:dict,plugin:Plugin):
        self.file_path = file_path
        self.configs = config   
        self.plugin = plugin    
        self.separators = [",","/t","/n",]
    def read_file(self) -> Plugin:
        try:
            print("this is text file reading (using open method)")
            if "delimiter" in self.configs and self.configs["delimiter"] not in self.separators:
                self.separators = [self.configs["delimiter"]] + self.separators
            self.process_text_file() 
            return self.plugin  
        except Exception as e:
            print(f"Error: error in reading text file:{e}")
            raise e
    def process_text_file(self):
        
        self.check_text_and_update_file()
        if "segment_split" in self.configs and self.configs["segment_split"] is not None:
            open_kwargs = {}
            if "encoding" in self.configs and self.configs["encoding"] is not None:
                open_kwargs["encoding"] = self.configs["encoding"]
            with open(self.file_path, 'r', **open_kwargs) as file:
                print(self.file_path)
                df = file.readlines()
                dic_df = self.plugin.segment_split(df,self.configs["segment_split"])
                self.plugin.file_dic = dic_df
                return
        else:    
            open_kwargs = {}
            if "encoding" in self.configs and self.configs["encoding"] is not None:
                open_kwargs["encoding"] = self.configs["encoding"]
            with open(self.file_path, **open_kwargs) as file:
                for separator in self.separators:
                    try:
                        if "skipFirstRows" in self.configs:
                            file_df_1 = self.plugin.read_csv(file_io = file,sep = separator,nrows = int(self.configs["skipFirstRows"]))
                            file_df_2  = self.plugin.read_csv(file_io = file,sep = separator,skiprows = int(self.configs["skipFirstRows"]))
                            self.plugin.file_dic[self.configs["file_upload_type"]] = file_df_2
                            self.plugin.file_dic["skip_df"] = file_df_1
                            
                            read_cell_value_within_file = (
                                self.configs["read_cell_value_within_file"] if "read_cell_value_within_file" in self.configs.keys() else None
                            )
                            if read_cell_value_within_file:
                                print(f"Reading {len(read_cell_value_within_file)} metadata fields...")
                                print(f"skip_df shape: {self.plugin.file_dic['skip_df'].shape}")
                                print(f"skip_df columns: {len(self.plugin.file_dic['skip_df'].columns)}")
                                
                                for item in read_cell_value_within_file:
                                    print(f"Reading metadata: {item['column_name']} at position ({item['row']}, {item['col']})")
                                    
                                    # Try to read the cell value, but handle out-of-bounds gracefully
                                    cell_value = self.plugin.get_cell_value(self.plugin.file_dic["skip_df"],int(item["col"]),int(item["row"]))
                                    print(f"cell_value: {cell_value}")
                                    
                                    # If cell_value is None (out-of-bounds), use a default value
                                    if cell_value is None:
                                        cell_value = "Metadata not accessible"
                                        print(f"Warning: Metadata field '{item['column_name']}' at position ({item['row']}, {item['col']}) is not accessible")
                                    
                                    self.plugin.file_dic[self.configs["file_upload_type"]] = self.plugin.add_column(
                                        self.plugin.file_dic[self.configs["file_upload_type"]],
                                        item["column_name"],
                                        cell_value
                                    )  
                        else:
                            file_df  = self.plugin.read_csv(file_io = file,sep = separator)
                            self.plugin.file_dic[self.configs["file_upload_type"]] = file_df
                        return 
                    except Exception as e:
                        print(f"Failed to read the file with separator {separator}",e)
                else:
                    print("Failed to read the file with any of the separators")
                    raise Exception("Unable to read the  TEXT file")
                
    def check_text_and_update_file(self,separator = None):
        #check for defective file headers and update them 
        try:
            open_kwargs = {}
            if "encoding" in self.configs and self.configs["encoding"] is not None:
                open_kwargs["encoding"] = self.configs["encoding"]
            with open(self.file_path, 'r', **open_kwargs) as file:
                print("file",file.tell())
                try:
                    if separator:
                        delimiter = separator
                    else:
                        sample_data = file.read(100000)  # Read a sample from the file
                        file.seek(0)  # Reset file pointer to the beginning
                        sniffer = csv.Sniffer()
                        dialect = sniffer.sniff(sample_data)
                        print("dialetc ==>",dialect)
                        delimiter = dialect.delimiter
                        
                        if delimiter.isalpha() : 
                            print("Un able to detect the delimiter == using delfault delimiter")
                            delimiter = ","
                    print(" fix ......... delimiter ==>",delimiter)
                except Exception as e :
                    print("UN-Able to detect the the delimiter , during that error occured => setting to defalut delimiter ")
                    delimiter = ","
   
                # Read the first line (header)
                header_line = file.readline().strip()
                
                # Read the second line (first data row) to infer the number of columns
                first_data_line = file.readline().strip()
                num_columns = first_data_line.count(delimiter) + 1

                # Check if the header has the correct number of delimiters
                if header_line.count(delimiter) + 1 < num_columns:
                    # Fix the header by appending the delimiter
                    print("Fixing the header line...")
                    header_line += delimiter 
                    file.seek(0)  # Reset file pointer
                    lines = file.readlines()
                    lines[0] = header_line + '\n'
                    with open(self.file_path, 'w', **open_kwargs) as corrected_file:
                        corrected_file.writelines(lines)
                    print(" ----- File correction is Completed  ----- ")
        except Exception as e:
            raise e
            print("Error is Reading the file for header correction")