from enum import Enum

class ConfigurationType(Enum):
    FILE_READ_CONFIG = "file_read_config"
    SCHEMA_CONFIG = "schema_config"
    DATA_PROFILE_CONFIG = "data_profile_config"
    TRANSFORMATION_CONFIG = "transformation_config"
    RECONCILIATION_CONFIG = "reconciliation_config"