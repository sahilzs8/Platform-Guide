from .Input import Input, registerInputSource
from ..schema.LocalFileInputConfiguration import LocalFileInputConfiguration

@registerInputSource(key="local")
class LoadFileFromLocal(Input):
    def __init__(self, config):
        self.config = config

    def get_data(self):
        # Handle both dictionary and LocalFileInputConfiguration input
        if isinstance(self.config, dict):
            return self.config.get("file_path")
        elif hasattr(self.config, 'file_path'):
            return self.config.file_path
        else:
            raise ValueError("Config must be a dictionary with 'file_path' key or LocalFileInputConfiguration object")
        