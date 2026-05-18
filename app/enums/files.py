from enum import Enum


class FileStatus(str, Enum):
    UPLOAD_INITIATED = "upload_initiated"
    UPLOADED = "uploaded"
    HEADER_IDENTIFIED = "header_identified"
    SCHEMA_DETECTED = "schema_detected"
    DATA_PROFILING_COMPLETED = "data_profiling_completed"
