from abc import ABC, abstractmethod


plugins_registry = {} 

class Plugin(ABC):
    file_dic = {}
    plugin_name = ''
    @abstractmethod
    def get_columns():
        pass
    @abstractmethod
    def set_columns():
        pass
    @abstractmethod
    def astype():
        pass
    @abstractmethod
    def apply_function():
        pass
    @abstractmethod
    def read_csv(file_path,sep,encoding):
        pass
    @abstractmethod
    def read_excel() :
        pass
    
    @abstractmethod
    def to_dict(key:str) -> dict:
        pass

    @abstractmethod
    def union_df():
        pass

    @abstractmethod
    def from_dictionary_to_df(data:dict):
        pass
    

    @abstractmethod
    def is_empty() -> bool:
        pass

    @abstractmethod
    def remove_matching_rows():
        pass

    @abstractmethod
    def find_by_keyword_top_down():
        pass 

    @abstractmethod
    def find_by_keyword_bottom_up():
        pass

    @abstractmethod
    def clear_header_value():
        pass 

    @abstractmethod
    def split_file() -> any:
        pass

    @abstractmethod
    def dropna():
        pass
    
    @abstractmethod
    def fillna():
        pass

    @abstractmethod
    def renaming_duplicate_columns():
        pass 

    @abstractmethod
    def get_row():
        pass

    @abstractmethod
    def df_to_file():
        pass

    @abstractmethod
    def skip_rows():
        pass

    @abstractmethod
    def add_column():
        pass

    @abstractmethod
    def parse_excel_sheet():
        pass
    
    @abstractmethod
    def get_sheet_names():
        pass
    
    @abstractmethod
    def remove_last_rows():
        pass
    
    @abstractmethod
    def filter_with_function():
        pass

    @abstractmethod
    def remove_repeated_headers():
        pass
    
    @abstractmethod
    def replace():
        pass

    @abstractmethod
    def format_new_line():
        pass

    @abstractmethod
    def len():
        pass
    
    @abstractmethod
    def format_column():
        pass

    @abstractmethod
    def format_column_names():
        pass
    @abstractmethod
    def forward_fill_column():
        pass

    @abstractmethod
    def create_index_column():
        pass
    
    @abstractmethod
    def segment_split():
        pass
    
    @abstractmethod
    def to_parquet():
        pass
    

def registerPlugin(key:str,overwrite=False):
    key = key.lower()
    if key in plugins_registry and not overwrite:
        raise Exception("Plugin already registered For plugin type: " + key +" DO you want to overwrite? Then set overwrite=True")
    def register(Class:Plugin):
        plugins_registry[key] = Class 
        return Class
    return register
def get_plugin_instance(key)-> Plugin:
    key = key.lower()
    if key not in plugins_registry:
        raise ValueError("The plugin not registered For plugin type: " + key)
    return plugins_registry[key] 
