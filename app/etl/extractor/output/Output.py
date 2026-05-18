from abc import ABC, abstractmethod


output_source_registry = {}




class Output(ABC):
    @abstractmethod
    def output_data():
        pass

def registerOutputSource(key:str,overwrite=False):
    key = key.lower()
    if key in output_source_registry and not overwrite:
        raise Exception(f"Output source already registered For source type: {key} DO you want to overwrite? Then set overwrite=True")
    def register(Class:Output):
        output_source_registry[key] = Class 
        return Class
    return register
def get_output_source_instance(key) -> Output:
    key = key.lower()
    if key not in output_source_registry:
        raise ValueError(f"The input source not registered For source type: {key}")
    return output_source_registry[key] 



