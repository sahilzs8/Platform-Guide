from abc import ABC, abstractmethod

file_type_registry = {} 

class FileReader(ABC):
    @abstractmethod
    def read_file():
        pass
    
def registerFileReader(key:str,overwrite=False):
    key = key.lower()
    if key in file_type_registry and not overwrite:
        raise Exception("File reader already registered For file type: " + key +" DO you want to overwrite? Then set overwrite=True")
    def register(Class:FileReader):
        file_type_registry[key] = Class 
        return Class
    return register
def get_file_reader_instance(key) -> FileReader:
    key = key.lower()
    if key not in file_type_registry:
        raise ValueError("File reader not registered For file type: " + key)
    return file_type_registry[key] 


