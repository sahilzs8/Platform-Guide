from dataclasses import dataclass

@dataclass
class LocalFileOutputConfiguration:
    file_path: str
    file_format: str
    