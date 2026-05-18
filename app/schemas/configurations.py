from pydantic import BaseModel
from typing import List, Optional, Union
from typing_extensions import TypeAlias
from .json_query import SQLCompatibleQuery
from enum import Enum

class AllowedDataType(str, Enum):
    """
    Enumeration of allowed data types for the derived column.
    """
    STRING = "string"
    INTEGER = "integer"
    LONG = "long"
    DOUBLE = "double"
    BOOLEAN = "boolean"
    TIMESTAMP = "timestamp"
    DATE = "date"
    JSON = "json"
    ARRAY = "array"
class ColumnTransformationConfig(BaseModel):        
    """
    Pydantic model for individual column transformation configuration.
    """
    columnName: str
    dataType: AllowedDataType
    targetName: str
    expression: Optional[str] = None
    date_format: Optional[List[str]] = None
    defaultValue: Optional[Union[str, int, float, bool]] = None

class TransformationConfig(BaseModel):
    """
    Pydantic model for the complete transformation configuration.
    """
    columns: List[ColumnTransformationConfig]

DerivedColumnConfig: TypeAlias = SQLCompatibleQuery 
