from dataclasses import dataclass

@dataclass
class S3FileInputConfigurations:
    bucket_name: str
    file_path: str
    