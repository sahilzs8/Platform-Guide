from abc import ABC, abstractmethod
class Input(ABC): 
    @abstractmethod
    def get_data():
        pass 




input_source_registry = {}

def registerInputSource(key:str,overwrite=False):
    key = key.lower()
    if key in input_source_registry and not overwrite:
        raise Exception("Input source already registered For source type: " + key +" DO you want to overwrite? Then set overwrite=True")
    def register(Class:Input):
        input_source_registry[key] = Class 
        return Class
    return register
def get_input_source_instance(key) -> Input:
    
    key = key.lower()
    print("input_registry",input_source_registry)
    if key not in input_source_registry:
        raise ValueError("The input source not registered For source type: " + key)
    return input_source_registry[key] 



