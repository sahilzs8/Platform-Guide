from app.repositories.configurations_repository import ConfigurationsRepository
from app.enums.configurations import ConfigurationType
from uuid import uuid4
from app.core.database import transaction
from typing import Optional, Dict, Any
from app.schemas.configurations import DerivedColumnConfig
from app.models.configuration import Configuration
import logging
from app.services.logging_service import get_logger  

logging.basicConfig(level=logging.INFO)
logger = get_logger(__name__)
class ConfigurationsService:
    def __init__(self, configurations_repo: ConfigurationsRepository):
        self.configurations_repo = configurations_repo

    async def _create_file_read_config_internal(self, file_id: str, config_data: Dict[Any, Any], db) -> Optional[str]:
        """
        Internal method to create a file read configuration entry.
        Requires a database session to be passed.
        
        Args:
            file_id: The file ID this configuration belongs to
            config_data: The configuration data as a dictionary
            db: Database session
            
        Returns:
            Optional[str]: The configuration ID if successful, None otherwise
        """
        try:
            config_entry = {
                "id": str(uuid4()),
                "file_id": file_id,
                "config_type": ConfigurationType.FILE_READ_CONFIG.value,
                "config_data": config_data
            }
            
            await self.configurations_repo.create({"data": config_entry}, db=db)
            return config_entry["id"]
            
        except Exception as e:
            raise Exception(f"Failed to create file read configuration: {str(e)}")

    @transaction
    async def create_file_read_config(self, file_id: str, config_data: Dict[Any, Any], db) -> Optional[str]:
        """
        Create a file read configuration entry.
        Uses transaction decorator to manage database session.
        
        Args:
            file_id: The file ID this configuration belongs to
            config_data: The configuration data as a dictionary
            db: Database session (managed by transaction decorator)
            
        Returns:
            Optional[str]: The configuration ID if successful, None otherwise
        """
        return await self._create_file_read_config_internal(file_id, config_data, db)

    async def _create_data_profile_config_internal(self, file_id: str, config_data: Dict[Any, Any], db) -> Optional[str]:
        """
        Internal method to create a data profile configuration entry.
        Requires a database session to be passed.
        
        Args:
            file_id: The file ID this configuration belongs to
            config_data: The configuration data as a dictionary
            db: Database session
            
        Returns:
            Optional[str]: The configuration ID if successful, None otherwise
        """
        try:
            config_entry = {
                "id": str(uuid4()),
                "file_id": file_id,
                "config_type": ConfigurationType.DATA_PROFILE_CONFIG.value,
                "config_data": config_data
            }
            
            await self.configurations_repo.create({"data": config_entry}, db=db)
            return config_entry["id"]
            
        except Exception as e:
            raise Exception(f"Failed to create data profile configuration: {str(e)}")

    @transaction
    async def create_data_profile_config(self, file_id: str, config_data: Dict[Any, Any], db) -> Optional[str]:
        """
        Create a data profile configuration entry.
        Uses transaction decorator to manage database session.
        
        Args:
            file_id: The file ID this configuration belongs to
            config_data: The configuration data as a dictionary
            db: Database session (managed by transaction decorator)
            
        Returns:
            Optional[str]: The configuration ID if successful, None otherwise
        """
        return await self._create_data_profile_config_internal(file_id, config_data, db) 

    @transaction
    async def add_derived_column_config(self, file_id: str, column_config_query: DerivedColumnConfig, db) -> Optional[str]:
        """
        Add a derived column configuration to the transformation config.
        Creates a new transformation config if none exists, or adds to existing config array.
        
        Args:
            file_id: The file ID this configuration belongs to
            column_config: The column transformation configuration to add
            db: Database session
            
        Returns:
            Optional[str]: The configuration ID if successful, None otherwise
        """
        try: 
            column_config_json = column_config_query.model_dump(exclude_none=True,by_alias=True)
            logger.info(f"Adding derived column config for file_id: {file_id}")
            
            # Try to find existing transformation config
            config_entry = await self.configurations_repo.find_one({
                "options": {
                    "where": {
                        "file_id": file_id, 
                        "config_type": ConfigurationType.TRANSFORMATION_CONFIG.value
                    }
                }
            }, db=db)

            if config_entry:
                logger.info(f"Found existing transformation config for file_id: {file_id}")
                # Update existing config
                config_data = config_entry.config_data
                new_columns = [c["alias"] for c in column_config_json["columns"] if "alias" in c]
                if "columns" not in config_data:
                    config_data["columns"] = column_config_json["columns"]
                else:
                    # Ensure no duplicate column names
                    new_columns = [c["alias"] for c in column_config_json["columns"] if "alias" in c ]
                    # Add all new columns and existing columns which are not overridden
                    modified_columns = []
                    for column in config_data["columns"]:
                        if column['alias'] not in new_columns:
                            modified_columns.append(column)
                    modified_columns.extend(column_config_json["columns"])
                    config_data["columns"] = modified_columns
                
                logger.info(f"Updating config with {len(column_config_json['columns'])} new columns")
                
                # Fix: Don't pass db to avoid nested transaction conflicts
                # The @transaction decorator on the repository method will handle the session
                update_result = await self.configurations_repo.update({
                    "data": {"config_data": config_data},
                    "options": {
                        "where": {
                            "id": config_entry.id
                        }
                    }
                })
                
                # Check if update was successful
                if update_result == 0:
                    logger.error(f"Update failed: No rows updated for config_entry.id: {config_entry.id}")
                    raise Exception("Failed to update configuration - no rows updated")
                
                logger.info(f"Successfully updated transformation config for file_id: {file_id}, updated_rows: {update_result}")
                return config_entry.id
            else:
                logger.info(f"Creating new transformation config for file_id: {file_id}")
                # Create new transformation config
                new_config_entry = {
                    "id": str(uuid4()),
                    "file_id": file_id,
                    "config_type": ConfigurationType.TRANSFORMATION_CONFIG.value,
                    "config_data": column_config_json
                }
                
                await self.configurations_repo.create({"data": new_config_entry}, db=db)
                logger.info(f"Successfully created new transformation config for file_id: {file_id}")
                return new_config_entry["id"]
                
        except Exception as e:
            logger.error(f"Failed to add derived column configuration for file {file_id}: {str(e)}")
            raise Exception(f"Failed to add derived column configuration: {str(e)}")

    @transaction
    async def add_derived_column_sql_config(self, file_id: str, sql_config: dict, db) -> Optional[str]:
        """
        Add a derived column SQL configuration to the transformation config.
        Creates a new transformation config if none exists, or adds to existing derived_columns array.

        Args:
            file_id: The file ID this configuration belongs to
            sql_config: Dictionary with sql_query, column_name, column_type
            db: Database session

        Returns:
            Optional[str]: The configuration ID if successful, None otherwise
        """
        try:
            logger.info(f"Adding derived column SQL config for file_id: {file_id}")

            # Try to find existing transformation config
            config_entry = await self.configurations_repo.find_one({
                "options": {
                    "where": {
                        "file_id": file_id,
                        "config_type": ConfigurationType.TRANSFORMATION_CONFIG.value
                    }
                }
            }, db=db)

            # Create the derived column entry for storage
            derived_column_entry = {
                "sql_query": sql_config.get("sql_query"),
                "column_name": sql_config.get("column_name"),
                "column_type": sql_config.get("column_type")
            }

            if config_entry:
                logger.info(f"Found existing transformation config for file_id: {file_id}")
                # Update existing config
                config_data = config_entry.config_data
                if "derived_columns" not in config_data:
                    config_data["derived_columns"] = []

                # Check for existing column with same name and replace
                column_name = sql_config.get("column_name")
                existing_names = [c.get("column_name") for c in config_data["derived_columns"]]
                if column_name in existing_names:
                    # Replace existing column config
                    config_data["derived_columns"] = [
                        c for c in config_data["derived_columns"]
                        if c.get("column_name") != column_name
                    ]

                config_data["derived_columns"].append(derived_column_entry)

                logger.info(f"Updating config with derived column: {column_name}")

                update_result = await self.configurations_repo.update({
                    "data": {"config_data": config_data},
                    "options": {
                        "where": {
                            "id": config_entry.id
                        }
                    }
                })

                if update_result == 0:
                    logger.error(f"Update failed: No rows updated for config_entry.id: {config_entry.id}")
                    raise Exception("Failed to update configuration - no rows updated")

                logger.info(f"Successfully updated transformation config with SQL for file_id: {file_id}")
                return config_entry.id
            else:
                logger.info(f"Creating new transformation config with SQL for file_id: {file_id}")
                # Create new transformation config
                new_config_entry = {
                    "id": str(uuid4()),
                    "file_id": file_id,
                    "config_type": ConfigurationType.TRANSFORMATION_CONFIG.value,
                    "config_data": {"derived_columns": [derived_column_entry]}
                }

                await self.configurations_repo.create({"data": new_config_entry}, db=db)
                logger.info(f"Successfully created new transformation config with SQL for file_id: {file_id}")
                return new_config_entry["id"]

        except Exception as e:
            logger.error(f"Failed to add derived column SQL configuration for file {file_id}: {str(e)}")
            raise Exception(f"Failed to add derived column SQL configuration: {str(e)}")


    async def _get_file_read_config_internal(self, file_id: str, db) -> Optional[Configuration]:
        """
        Internal method to retrieve the file read configuration for a specific file.
        Requires a database session to be passed.
        
        Args:
            file_id (str): The file ID to retrieve configuration for
            db: Database session
            
        Returns:
            Optional[Configuration]: The file read configuration if found, None otherwise
        """
        return await self.configurations_repo.find_one({
            "options": {
                "where": {
                    "file_id": file_id,
                    "config_type": ConfigurationType.FILE_READ_CONFIG.value
                }
            }
        }, db=db)

    @transaction
    async def get_file_read_config(self, file_id: str, db) -> Optional[Configuration]:
        """
        Retrieve the file read configuration for a specific file.
        Uses transaction decorator to manage database session.
        
        This method fetches the header identification configuration that contains:
        - Header row indices
        - Column headers
        - Repeated header information
        - File reading parameters
        
        Args:
            file_id (str): The file ID to retrieve configuration for
            db: Database session (managed by transaction decorator)
            
        Returns:
            Optional[Configuration]: The file read configuration if found, None otherwise
            
        Raises:
            Exception: If database query fails
        """
        return await self._get_file_read_config_internal(file_id, db)
        
    @transaction    
    async def _create_transformation_config_internal(self, file_id: str, config_data: Dict[Any, Any], db) -> Optional[str]:
        """
        Internal method to create a transformation configuration entry for a file.
        Requires a database session to be passed.
        
        Args:
            file_id (str): The file ID this configuration belongs to
            config_data (Dict[Any, Any]): The transformation configuration data
            db: Database session
            
        Returns:
            Optional[str]: The configuration ID if successful, None otherwise
        """
        try:
            config_entry = {
                "id": str(uuid4()),
                "file_id": file_id,
                "config_type": ConfigurationType.TRANSFORMATION_CONFIG.value,
                "config_data": config_data          
            }
            
            await self.configurations_repo.create({"data": config_entry}, db=db)
            return config_entry["id"]
            
        except Exception as e:
            raise Exception(f"Failed to create transformation configuration: {str(e)}")

    @transaction
    async def create_transformation_config(self, file_id: str, config_data: Dict[Any, Any], db) -> Optional[str]:
        """
        Create a transformation configuration entry for a file.
        Uses transaction decorator to manage database session.
        
        This method creates a new transformation configuration that contains:
        - Schema detection results
        - Column transformations
        - Data type mappings
        - Processing rules
        
        The transformation config is used to define how the file data should be
        processed and transformed during the data pipeline.
        
        Args:
            file_id (str): The file ID this configuration belongs to
            config_data (Dict[Any, Any]): The transformation configuration data
            db: Database session (managed by transaction decorator)
            
        Returns:
            Optional[str]: The configuration ID if successful, None otherwise
            
        Raises:
            Exception: If configuration creation fails
        """
        return await self._create_transformation_config_internal(file_id, config_data, db)
   
    @transaction
    async def get_transformation_config_internal(self, file_id,db):
        return await self.configurations_repo.find_one({
            "options": {
                "where": {
                    "file_id": file_id,
                    "config_type": ConfigurationType.TRANSFORMATION_CONFIG.value
                }
            }
        }, db=db)
             
    
    async def _create_schema_config_internal(self, file_id: str, config_data: Dict[Any, Any], db) -> Optional[str]:
        """
        Internal method to create a schema configuration entry for a file.
        Requires a database session to be passed.
        
        Args:
            file_id (str): The file ID this configuration belongs to
            config_data (Dict[Any, Any]): The transformation configuration data
            db: Database session
            
        Returns:
            Optional[str]: The configuration ID if successful, None otherwise
        """

        try:
            config_entry = {
                "id": str(uuid4()),
                "file_id": file_id,
                "config_type": ConfigurationType.SCHEMA_CONFIG.value,
                "config_data": config_data          
            }
            
            await self.configurations_repo.create({"data": config_entry}, db=db)
            return config_entry["id"]
            
        except Exception as e:
            logger.error(f"Failed to create schema configuration for file {file_id}: {str(e)}")
            raise Exception(f"Failed to create schema configuration: {str(e)}")

    @transaction
    async def create_schema_config(self, file_id: str, config_data: Dict[Any, Any], db=None) -> Optional[str]:
        """
        Create a schema configuration entry for a file.
        Uses transaction decorator to manage database session.

        This method creates a new schema configuration that contains:
        - Schema detection results
        - Data type mappings
    
        
        The schema config is used to define how the file data should be
        read in the data pipeline.
        
        Args:
            file_id (str): The file ID this configuration belongs to
            config_data (Dict[Any, Any]): The schema configuration data
            db: Database session (managed by transaction decorator)
            
        Returns:
            Optional[str]: The configuration ID if successful, None otherwise
            
        Raises:
            Exception: If configuration creation fails
        """
        return await self._create_schema_config_internal(file_id, config_data, db)