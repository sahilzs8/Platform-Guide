from pydantic import BaseModel, Field
from typing import Literal, List, Optional


class SampleDataRequest(BaseModel):
    file_id: str
    columns: List[str]
    
    class Config:
        json_schema_extra = {
            "example": {
                "file_id": "123e4567-e89b-12d3-a456-426614174000",
                "columns": ["column1", "column2", "column3"]
            }
        }

class PresignRequest(BaseModel):
    group_name: str
    group_level_name: str
    filename: str


class CompleteUploadRequest(BaseModel):
    """Request schema for completing file upload"""
    file_id: str = Field(..., description="File identifier returned from upload initiation")
    
    class Config:
        json_schema_extra = {
            "example": {
                "file_id": "123e4567-e89b-12d3-a456-426614174000"
            }
        }


class ProfileDataRequest(BaseModel):
    """Request schema for profiling file data"""
    file_id: str = Field(..., description="File identifier to profile")
    
    class Config:
        json_schema_extra = {
            "example": {
                "file_id": "123e4567-e89b-12d3-a456-426614174000"
            }
        }


class FileUploadCompletedResponse(BaseModel):
    """Response schema for completed file upload"""
    file_id: str = Field(..., description="File identifier")
    status: str = Field(..., description="Updated file status")
    
    class Config:
        json_schema_extra = {
            "example": {
                "file_id": "123e4567-e89b-12d3-a456-426614174000",
                "status": "uploaded"
            }
        }
class ReconProcessInitiatedResponse(BaseModel):
    """Response schema for completed file upload"""
    recon_job_id: str = Field(..., description="Recon Job identifier")
    file_id_1: str = Field(..., description="File 1 identifier ")
    file_id_2: str = Field(..., description="File 2 identifier")
    status: str = Field(..., description="Updated file status")
    
    class Config:
        json_schema_extra = {
            "example": {
                "file_id": "123e4567-e89b-12d3-a456-426614174000",
                "status": "uploaded"
            }
        }

class UpdateFileStatusRequest(BaseModel):
    """Request schema for updating file status"""
    file_id: str = Field(..., description="File identifier to update")
    status: Literal["transformation_configured"] = Field(..., description="New file status")
    
    class Config:
        json_schema_extra = {
            "example": {
                "file_id": "123e4567-e89b-12d3-a456-426614174000",
                "status": "transformed"
            }
        }
        
class GenerateDerivedColumnRequest(BaseModel):
    """Request schema for generating a derived column"""
    file_id: str = Field(..., description="File identifier to generate derived column for")
    user_input: str = Field(..., description="User input for deriving the column")
    
    class Config:
        json_schema_extra = {
            "example": {
                "file_id": "123e4567-e89b-12d3-a456-426614174000",  
                "user_input": "Create a new column 'activity_status' based on order details. If order_id contains a hyphen and type is 'zomato' or 'swiggy' or if tab_type or open_time is null, or if order_id contains 'E+' (case-insensitive), then it's False, otherwise True."
            }
        }

class GenerateDerivedColumnResponse(BaseModel):
    """Response schema for generating a derived column"""
    column_config: dict = Field(..., description="Generated derived column configuration")
    
    class Config:
        json_schema_extra = {
            "example": {
                "column_config": {
                    "columnName": "activity_status",
                    "dataType": "boolean",
                    "targetName": "activity_status",
                    "expression": "CASE WHEN (INSTR(order_id, '-') > 0 AND type IN ('zomato', 'swiggy')) OR tab_type IS NULL OR open_time IS NULL OR UPPER(order_id) LIKE '%E+%' THEN false ELSE true END"
                }
            }
        }
        
class JoinKeysRequest(BaseModel):       
    """Request schema for identifying join keys"""
    file_id_1: str = Field(..., description="File identifier of the first file")
    file_id_2: str = Field(..., description="File identifier of the second file")
    
    class Config:
        json_schema_extra = {
            "example": {
                "file_id_1": "123e4567-e89b-12d3-a456-426614174000",
                "file_id_2": "123e4567-e89b-12d3-a456-426614174001"     
            }
        }

class ReconConfigRequest(BaseModel):       
    """Request schema for identifying join keys"""
    file_id_1: str = Field(..., description="File identifier of the first file")
    file_id_2: str = Field(..., description="File identifier of the second file")
    
    class Config:
        json_schema_extra = {
            "example": {
                "file_id_1": "123e4567-e89b-12d3-a456-426614174000",
                "file_id_2": "123e4567-e89b-12d3-a456-426614174001"     
            }
        }
class UpdateReconConfigRequest(BaseModel):
    job_id: str = Field(..., description="Reconciliation job ID to update Reconciliation configuration")
    user_input: str = Field(..., description="User instruction/feedback for Reconciliation Configuration")

class RunReconciliationRequest(BaseModel):
    job_id: str = Field(..., description="Reconciliation job ID to run Reconciliation")
    group_name: str = Field(..., description="Group name for the reconciliation job")
    group_level_name: str = Field(..., description="Group level name for the reconciliation job")

class DetectSchemaRequest(BaseModel):
    """Request schema for detecting file schema"""
    file_id: str = Field(..., description="File identifier to detect schema for")
    
    class Config:
        json_schema_extra = {
            "example": {
                "file_id": "123e4567-e89b-12d3-a456-426614174000"
            }
        }

class BulkDetectSchemaRequest(BaseModel):
    """Request schema for detecting schema for multiple files"""
    file_ids: List[str] = Field(..., description="List of file identifiers to detect schema for", min_items=1, max_items=100)
    
    class Config:
        json_schema_extra = {
            "example": {
                "file_ids": [
                    "123e4567-e89b-12d3-a456-426614174000",
                    "123e4567-e89b-12d3-a456-426614174001",
                    "123e4567-e89b-12d3-a456-426614174002"
                ]
            }
        }

class BulkDetectSchemaResponse(BaseModel):
    """Response schema for bulk schema detection"""
    total_files: int = Field(..., description="Total number of files processed")
    successful_files: int = Field(..., description="Number of files successfully queued for schema detection")
    failed_files: int = Field(..., description="Number of files that failed to be queued")
    successful_file_ids: List[str] = Field(..., description="List of file IDs successfully queued")
    failed_file_ids: List[str] = Field(..., description="List of file IDs that failed to be queued")
    errors: List[str] = Field(default=[], description="List of error messages for failed files")
    
    class Config:
        json_schema_extra = {
            "example": {
                "total_files": 3,
                "successful_files": 2,
                "failed_files": 1,
                "successful_file_ids": [
                    "123e4567-e89b-12d3-a456-426614174000",
                    "123e4567-e89b-12d3-a456-426614174001"
                ],
                "failed_file_ids": [
                    "123e4567-e89b-12d3-a456-426614174002"
                ],
                "errors": [
                    "File not found: 123e4567-e89b-12d3-a456-426614174002"
                ]
            }
        }

class UpdateHeaderIdentificationRequest(BaseModel):
    """Request schema for updating header identification"""
    file_id: str = Field(..., description="File identifier to update header identification")
    user_input: str = Field(..., description="User feedback/instructions for header identification")
    
    class Config:
        json_schema_extra = {
            "example": {
                "file_id": "123e4567-e89b-12d3-a456-426614174000",
                "user_input": "The header should be at row 2 instead of row 0"
            }
        }

class ExcelFormulaToDerivedColumnRequest(BaseModel):
    """Request schema for converting Excel formula to derived column"""
    file_id: str = Field(..., description="File identifier to add derived column to")
    column_names: List[str] = Field(..., description="List of column names to use in the formula")
    excel_formula: str = Field(..., description="Excel formula to convert to PySpark expression")
    target_column_name: str = Field(..., description="Name for the new derived column")
    
    class Config:
        json_schema_extra = {
            "example": {
                "file_id": "123e4567-e89b-12d3-a456-426614174000",
                "column_names": ["order_id", "type", "tab_type", "open_time"],
                "excel_formula": "=IF(AND(ISNUMBER(FIND(\"-\",A1)),OR(B1=\"zomato\",B1=\"swiggy\")),\"False\",\"True\")",
                "target_column_name": "activity_status"
            }
        }