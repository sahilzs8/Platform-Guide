
import os
from .Input import Input, registerInputSource
from ..schema.S3FileInputConfigurations import S3FileInputConfigurations
from app.services.s3_service import S3Service
from app.utils.file_utils import FileUtils


@registerInputSource(key="s3")
class LoadFileFromS3(Input):
    def __init__(self,s3_file_configs:S3FileInputConfigurations):
        self.s3_config  = s3_file_configs
        self.s3_service = S3Service()
        self.file_utils = FileUtils()
    def download_from_s3(self):
        try:
            local_file = self.file_utils.get_temp_file_path(self.s3_config.file_path.split("/")[-1])
            if self.s3_service.download_object(self.s3_config.file_path, local_file, self.s3_config.bucket_name):
                return local_file
        except Exception as e:
            print("Error in downloading file from s3:", e)
            raise e 
    def get_data(self):
        return self.download_from_s3()
