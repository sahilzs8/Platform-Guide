from __future__ import annotations

from enum import Enum
from typing import List, Optional, Union, Literal

from pydantic import BaseModel, Field, RootModel

class BaseModel1(BaseModel):
    class Config:
        use_enum_values = True 
        serialize_by_alias=True
        # extra = "forbid"  # Ensure no extra fields are allowed


class FileFormat(Enum):
    csv = 'csv'
    tsv = 'tsv'
    txt = 'txt'
    xls = 'xls'
    xlsx = 'xlsx'


class HeaderRowOffset(BaseModel1):
    row: int
    column: Optional[int] = None


class HeaderItem(BaseModel1):
    name: str
    map_to: Optional[str] = Field(
        None, description='Optional column name to map this header to during parsing'
    )


class Boundary1(BaseModel1):
    type: Literal['header_match'] = 'header_match'
    match_columns: List[str]


class Boundary2(BaseModel1):
    type: Literal['search'] = 'search'
    search: str


class Boundary3(BaseModel1):
    type: Literal['regex'] = 'regex'
    regex: str


class Boundary4(BaseModel1):
    type: Literal['empty_line'] = 'empty_line'


class AbsoluteOffset(BaseModel1):
    row: int


class Boundary5(BaseModel1):
    type: Literal['fixed_lines'] = 'fixed_lines'
    absolute_offset: AbsoluteOffset


class Boundary6(BaseModel1):
    type: Literal['next_table'] = 'next_table'   


class Boundary7(BaseModel1):
    type: Literal['eof'] = 'eof'


class Boundary(RootModel[Union[
        Boundary1, Boundary2, Boundary3, Boundary4, Boundary5, Boundary6, Boundary7
    ]]):
    pass


class DataArea(BaseModel1):
    delimiter: Optional[str] = None
    start_boundary: List[Boundary] = Field(..., min_items=1)
    end_boundary: List[Boundary] = Field(..., min_items=1)


class Position(Enum):
    above = 'above'
    below = 'below'


class Type(Enum):
    string = 'string'
    number = 'number'
    date = 'date'


class RelativeOffset1(BaseModel1):
    row: int
    column: int

class RelativeOffset(BaseModel1):
    relative_offset: RelativeOffset1 


class RegexCapture(BaseModel1):
    regex_capture: str = Field(
        ..., description='Regular expression capture pattern to extract information'
    )


class FieldModel(BaseModel1):
    column_name: str
    type: Optional[Type] = 'string'
    capture_logic: Union[RegexCapture,RelativeOffset]


class FilePath(BaseModel1):
    file_path: RegexCapture


class MetaData(BaseModel1):
    name: str
    position: Optional[Position] = Field(
        None, description='Location of metadata relative to the table'
    )
    source: Union[DataArea, FilePath]
    fields: List[FieldModel] = Field(..., min_items=1)


class TableDatum(BaseModel1):
    name: str
    num_columns: int = Field(..., description='Expected number of columns')
    allow_repeated_headers: Optional[bool] = Field(
        True, description='Whether headers may appear again within the data section'
    )
    header_row_offset: Optional[HeaderRowOffset] = Field(
        None,
        description='Relative offset to the header row from the start of the data area',
    )
    header: List[HeaderItem] = Field(
        ..., description='Header configuration with optional column mapping'
    )
    skip_rows_after_header: Optional[int] = 0
    data_area: DataArea
    meta_data: Optional[List[MetaData]] = None


class FileReadConfiguration(BaseModel1):
    file_format: FileFormat
    delimiter: str = Field(..., description='Default delimiter for parsing the file')
    encoding: Optional[str] = 'utf-8-sig'
    table_data: List[TableDatum]


HeaderRowOffset.model_rebuild()
HeaderItem.model_rebuild()
Boundary1.model_rebuild()
Boundary2.model_rebuild()
Boundary3.model_rebuild()
Boundary4.model_rebuild()
AbsoluteOffset.model_rebuild()
Boundary5.model_rebuild()
Boundary6.model_rebuild()
Boundary7.model_rebuild()
Boundary.model_rebuild()
DataArea.model_rebuild()
RelativeOffset.model_rebuild()
RegexCapture.model_rebuild()
FieldModel.model_rebuild()
FilePath.model_rebuild()
MetaData.model_rebuild()
TableDatum.model_rebuild()
FileReadConfiguration.model_rebuild()
