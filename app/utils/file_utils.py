import os
from app.models import File
from pathlib import Path
from app.services.logging_service import get_logger
import shutil
from typing import Dict, Any

class FileUtils:
    """Utility class for file operations"""
    
    def __init__(self):
        # Get the project root directory (parent of app directory)
        self.project_root = Path(__file__).parent.parent.parent
    
    def generate_unique_user_id(self, user_id: str, file_id: str) -> str:
        """
        Generate a unique user ID by combining user_id with file_id.
        Uses direct string concatenation since length won't exceed limits.
        
        Args:
            user_id: The base user ID
            file_id: The file identifier
            
        Returns:
            str: Unique user ID using direct concatenation
        """
        return f"{user_id}_{file_id}"
    
    def generate_unique_user_id_for_join_keys(self, user_id: str, file_id_1: str, file_id_2: str) -> str:
        """
        Generate a unique user ID by combining user_id with both file_ids for join key operations.
        Uses direct string concatenation since length won't exceed limits.
        
        Args:
            user_id: The base user ID
            file_id_1: The first file identifier
            file_id_2: The second file identifier
            
        Returns:
            str: Unique user ID using direct concatenation
        """
        return f"{user_id}_{file_id_1}_{file_id_2}"
    
    def get_local_file_path(self, file_record: File) -> str:
        """
        Get the local file path for a file record.
        Structure: tmp/{user_id}/{file_id}/original.{ext}

        Args:
            file_record: The file record from database

        Returns:
            str: Local file path
        """
        # Get file extension from original filename
        _, ext = os.path.splitext(file_record.original_filename)
        return str(self.project_root / "tmp" / str(file_record.user_id) / str(file_record.id) / f"original{ext}")
    
    def get_local_sampled_data_path(self, file_record: File) -> str:
        """
        Get the local sampled data path for a file record.
        Structure: tmp/{user_id}/{file_id}/sampled.csv

        Args:
            file_record: The file record from database

        Returns:
            str: Local sampled data path
        """
        return str(self.project_root / "tmp" / str(file_record.user_id) / str(file_record.id) / "sampled.csv")
    
    def generate_local_sampled_data_path(self, file_record: File) -> str:
        """
        Generate local path for sampled data with .csv extension
        Structure: tmp/{user_id}/{file_id}/sampled.csv

        Args:
            file_record: The file record from database

        Returns:
            str: Generated local sampled data path with .csv extension
        """
        return str(self.project_root / "tmp" / str(file_record.user_id) / str(file_record.id) / "sampled.csv")
    
    def generate_local_extracted_data_path(self, file_record: File) -> str:
        """
        Generate local path for full extracted data with .csv extension
        Structure: tmp/{user_id}/{file_id}/extracted.csv

        Args:
            file_record: The file record from database

        Returns:
            str: Generated local extracted data path with .csv extension
        """
        return str(self.project_root / "tmp" / str(file_record.user_id) / str(file_record.id) / "extracted.csv")

    def generate_local_schema_data_path(self, file_record: File) -> str:
        """
        Generate local path for schema-applied data with .csv extension
        Structure: tmp/{user_id}/{file_id}/with_schema.csv

        Args:
            file_record: The file record from database

        Returns:
            str: Generated local schema data path with .csv extension
        """
        return str(self.project_root / "tmp" / str(file_record.user_id) / str(file_record.id) / "with_schema.csv")

    def generate_transformed_data_path(self, file_record: File) -> str:
        """
        Generate local path for full transformed data with .csv extension
        Structure: tmp/{user_id}/{file_id}/transformed_full.csv

        Args:
            file_record: The file record from database

        Returns:
            str: Generated local full transformed data path with .csv extension
        """
        return str(self.project_root / "tmp" / str(file_record.user_id) / str(file_record.id) / "transformed_full.csv")

    def generate_transformed_sample_data_path(self, file_record: File) -> str:
        """
        Generate local path for transformed sample data with .csv extension
        Structure: tmp/{user_id}/{file_id}/transformed.csv

        Args:
            file_record: The file record from database

        Returns:
            str: Generated local transformed sample data path with .csv extension
        """
        return str(self.project_root / "tmp" / str(file_record.user_id) / str(file_record.id) / "transformed.csv")
    
    def adapt_file_read_config_to_etl(self, current_config: Dict[str, Any], file_record: File) -> Dict[str, Any]:
        """
        Adapter function to convert new file read configuration to ETL module format.
        
        Mapping rules:
        1. file_format, delimiter, encoding => direct mapping
        2. plugin => always pandas
        3. input_type and output_type => always "local"
        4. file_upload_type => file record name
        5. file_path => from file record
        6. skipFirstRows => skip_rows_after_header + header_row_offset.row
        7. repeated_headers => allow_repeated_headers
        8. skip_cleansing => true
        9. internal_skip => header_row_offset.row
        10. remove_from_last => data_area.end_boundary.absolute_offset.row
        11. skip split_files, sheets, dynamic_sheets, transform_option
        12. external_columns => REMOVED (not used by ETL module)
        13. read_cell_value_within_file => from metadata boundaries
        14. segment_split => table_data array if multiple values, else outer properties
        
        Args:
            current_config: New header identification configuration
            file_record: The file record from database
            
        Returns:
            Dict[str, Any]: Configuration adapted for ETL module
        """
        print(f"current_config: {current_config}")
        # Add null check for current_config
        if not current_config:
            raise ValueError("current_config cannot be None or empty")
        
        # Get the local file path using the existing method
        local_file_path = self.get_local_file_path(file_record)
        
        # Extract the file_read_configuration from the config
        file_config = current_config.get('file_read_configuration', current_config)
        
        # 1. Direct mapping for basic fields
        file_format = file_config.get('file_format')
        if not file_format:
            file_extension = os.path.splitext(file_record.storage_path)[1].lower()
            file_format_map = {
                '.csv': 'csv',
                '.tsv': 'tsv',
                '.xlsx': 'xlsx', 
                '.xls': 'xls',
                '.xlsb': 'xlsb',
                '.txt': 'txt'
            }
            file_format = file_format_map.get(file_extension, 'csv')
        
        delimiter = file_config.get('delimiter', ',')
        encoding = file_config.get('encoding', 'utf-8-sig')
        
        # Initialize ETL configuration with basic settings
        etl_config = {
            # 1. Direct mapping
            "file_format": file_format,
            "delimiter": delimiter,
            "encoding": encoding,
            
            # 2. Always pandas
            "plugin": "pandas",
            
            # 3. Always local
            "input_type": "local",
            "output_type": "local",
            
            # 4. File record name
            "file_upload_type": file_record.name if hasattr(file_record, 'name') else "main",
            
            # 5. File path from file record
            "file_path": local_file_path,
            
            # Initialize other fields
            "skipFirstRows": 0,
            "repeated_headers": False,
            "internal_skip": 0,
            "remove_from_last": 0,
            "skip_cleansing": True
        }
        
        # Process table_data if available
        table_data = file_config.get('table_data', [])
        if table_data:
            # For now, we'll use the first table configuration
            primary_table = table_data[0]
            
            # 6. skipFirstRows = skip_rows_after_header + header_row_offset.row
            header_offset = primary_table.get('header_row_offset', {})
            header_row = header_offset.get('row', 0)
            skip_after_header = primary_table.get('skip_rows_after_header', 0)
            
            if header_row is not None and header_row > 0:
                etl_config["skipFirstRows"] = header_row + skip_after_header
            else:
                etl_config["skipFirstRows"] = skip_after_header
            
            # 7. repeated_headers = allow_repeated_headers
            allow_repeated_headers = primary_table.get('allow_repeated_headers', False)
            etl_config["repeated_headers"] = allow_repeated_headers
            
            # 8. skip_column_cleaning = True (to prevent unnamed columns)
            etl_config["skip_column_cleaning"] = True
            
            # Alternative: Use gentle column cleaning that preserves more original names
            # etl_config["gentle_column_cleaning"] = True  # Uncomment if you want this instead
            
            # 9. internal_skip = header_row_offset.row
            if header_row is not None and header_row > 0:
                etl_config["internal_skip"] = header_row
            
            # 10. remove_from_last = data_area.end_boundary.absolute_offset.row
            data_area = primary_table.get('data_area', {})
            if data_area:
                end_boundaries = data_area.get('end_boundary', [])
                if end_boundaries:
                    for boundary in end_boundaries:
                        if boundary and boundary.get('type') == 'fixed_lines':
                            absolute_offset = boundary.get('absolute_offset', {})
                            if absolute_offset and 'row' in absolute_offset and absolute_offset['row'] is not None:
                                etl_config["remove_from_last"] = absolute_offset['row']
                                break
            

            
            # 13. read_cell_value_within_file from metadata boundaries and fields
            meta_data = primary_table.get('meta_data', [])
            read_cell_values = []  # Initialize outside the if block
            if meta_data:
                for meta_item in meta_data:
                    if meta_item and isinstance(meta_item, dict):
                        meta_source = meta_item.get('source', {})
                        meta_fields = meta_item.get('fields', [])
                        
                        if meta_source and meta_fields:
                            # Get the start boundary absolute offset as the base position
                            start_boundary = meta_source.get('start_boundary', [])
                            base_row = 0
                            base_col = 0
                            
                            for boundary in start_boundary:
                                if boundary and boundary.get('type') == 'fixed_lines':
                                    absolute_offset = boundary.get('absolute_offset', {})
                                    if absolute_offset:
                                        base_row = absolute_offset.get('row', 0) or 0
                                        base_col = absolute_offset.get('column', 0) or 0
                                    break
                            
                            # Calculate absolute positions for each field
                            for field in meta_fields:
                                if field and isinstance(field, dict):
                                    relative_offset = field.get('relative_offset', {})
                                    if relative_offset:
                                        # Calculate absolute position: base + relative
                                        absolute_row = base_row + relative_offset.get('row', 0)
                                        absolute_col = base_col + relative_offset.get('column', 0)
                                        
                                        read_cell_values.append({
                                            "row": absolute_row,
                                            "col": absolute_col,
                                            "column_name": field.get('column_name', 'unknown_field')
                                        })
                
            if read_cell_values:
                etl_config["read_cell_value_within_file"] = read_cell_values
            
            # 14. segment_split logic
            if len(table_data) > 1:
                # Multiple tables - create segment_split
                segments = []
                for table in table_data:
                    table_name = table.get('name', 'table')
                    header_offset = table.get('header_row_offset', {})
                    header_row = header_offset.get('row', 0)
                    
                    segments.append({
                        "name": table_name,
                        "start_marker": f"table_{table_name}",
                        "end_marker": "end_of_table",
                        "skip_last_row": False,
                        "skip_lines_after_start": header_row
                    })
                
                etl_config["segment_split"] = {"segments": segments}
            else:
                # Single table - use outer properties
                etl_config["segment_split"] = None
        
        # Generate output file path for ETL module
        input_filename = os.path.splitext(os.path.basename(file_record.storage_path))[0]
        output_filename = f"{input_filename}_etl_output{os.path.splitext(file_record.storage_path)[1]}"
        output_file_path = os.path.join(os.path.dirname(local_file_path), output_filename)
        etl_config["output_file_path"] = output_file_path
        
        print(f"ETL config: {etl_config}")
        
        return etl_config
    
    def delete_files(self, file_paths: list) -> dict:
        """
        Delete a list of files and directories.
        
        Args:
            file_paths: List of file/directory paths to delete
            
        Returns:
            dict: Result containing deleted files count, deleted files list, and any errors
        """

        
        logger = get_logger(__name__)
        
        deleted_files = []
        deletion_errors = []
        
        for file_path in file_paths:
            try:
                if os.path.isfile(file_path):
                    os.remove(file_path)
                    deleted_files.append(file_path)
                    logger.debug(f"Deleted file: {file_path}")
                elif os.path.isdir(file_path):
                    shutil.rmtree(file_path)
                    deleted_files.append(file_path)
                    logger.debug(f"Deleted directory: {file_path}")
                else:
                    logger.warning(f"Path does not exist or is not a file/directory: {file_path}")
            except Exception as e:
                error_msg = f"Failed to delete {file_path}: {str(e)}"
                deletion_errors.append(error_msg)
                logger.error(error_msg)
        
        return {
            "deleted_files_count": len(deleted_files),
            "deleted_files": deleted_files,
            "deletion_errors": deletion_errors,
            "success": len(deletion_errors) == 0
        } 