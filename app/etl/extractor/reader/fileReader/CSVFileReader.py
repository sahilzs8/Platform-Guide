from ..Reader import registerFileReader
from .TextFileReader import TextFileReader 
from ...plugins.Plugin import Plugin


@registerFileReader(key="csv")
@registerFileReader(key="txt")
class CSVFileReader(TextFileReader):
    def read_file(self) -> Plugin:
        try:
            #checking header issue and fixing it 
            separator = self.configs["delimiter"] if "delimiter" in self.configs else None
            encoding = self.configs["encoding"] if "encoding" in self.configs else None
            self.check_text_and_update_file(separator)
            if "segment_split" in self.configs and self.configs["segment_split"] is not None:
                raise Exception("File Reading for Segment split is Triggered")
            if "skipFirstRows" in self.configs :
                self.plugin.file_dic["skip_df"] = self.plugin.read_csv(
                    file_io = self.file_path,
                    nrows = self.configs["skipFirstRows"],
                    sep = separator,
                    encoding = encoding
                )
                self.plugin.file_dic[self.configs["file_upload_type"]] = self.plugin.read_csv(
                    file_io = self.file_path,
                    skiprows = self.configs["skipFirstRows"],
                    sep = separator,
                    encoding = encoding
                )
                print(self.plugin.file_dic[self.configs["file_upload_type"]])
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
                        cell_value = self.plugin.get_cell_value(self.plugin.file_dic["skip_df"],col=int(item["col"]),row=int(item["row"]))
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
                self.plugin.file_dic[self.configs["file_upload_type"]] = self.plugin.read_csv(
                    file_io = self.file_path,
                    sep = separator,
                    encoding = encoding
                )
            return self.plugin
        except Exception as e:
            print(f"Error: error in reading csv file:{e}")
            print(" ---- > Using primitive file reading <-----")
            return super().read_file()