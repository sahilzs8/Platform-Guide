from .Output import Output, registerOutputSource
from ..plugins.Plugin import Plugin

@registerOutputSource(key="local")
class LocalFileOutput(Output):
    def __init__(self, plugin_object: Plugin, config:dict):
        self.config = config
        self.plugin_object = plugin_object
        
    def output_data(self):
        self.plugin_object.df_to_file(self.plugin_object.file_dic[self.config["file_upload_type"]],self.config["file_format"],self.config["output_file_path"])
        return self.config["output_file_path"]
        
        