from typing import Dict, Generic, TypeVar, Optional, List
from abc import ABC, abstractmethod

# Generic type for manager classes
ManagerType = TypeVar('ManagerType')

class BaseRegistry(Generic[ManagerType], ABC):
    """
    Base registry class that provides common functionality for all registries.
    Generic type allows different manager types to be stored.
    """
    
    def __init__(self):
        self._managers: Dict[str, ManagerType] = {}
    
    async def get_manager(self, manager_id: str, create_if_not_exists: bool = False, db=None) -> Optional[ManagerType]:
        """
        Get existing manager instance or create new one if create_if_not_exists is True.
        
        Args:
            manager_id: Unique identifier for the manager
            db: Database session (optional, required if create_if_not_exists=True)
            create_if_not_exists: If True, create new instance if one doesn't exist
            
        Returns:
            Manager instance or None if not found and create_if_not_exists is False
        """
        # If manager exists, return it regardless of create_if_not_exists flag
        if manager_id in self._managers:
            return self._managers[manager_id]
        
        # If manager doesn't exist and we're not supposed to create one, return None
        if not create_if_not_exists:
            return None
            
        # Create new manager, register it, and return it
        new_manager = await self._create_manager(manager_id, db)
        if new_manager:
            self.register_manager(manager_id, new_manager)
            return new_manager
        
        return new_manager  # Return the manager even if registration fails
    
    def register_manager(self, manager_id: str, manager: ManagerType) -> None:
        """
        Register a manager instance.
        
        Args:
            manager_id: Unique identifier for the manager
            manager: Manager instance to register
        """
        self._managers[manager_id] = manager
    
    def get_managers(self, manager_ids: List[str]) -> Dict[str, Optional[ManagerType]]:
        """
        Get multiple managers by their IDs.
        
        Args:
            manager_ids: List of manager identifiers
            
        Returns:
            Dictionary mapping manager_id to manager instance (or None if not found)
        """
        result = {}
        for manager_id in manager_ids:
            result[manager_id] = self._managers.get(manager_id)
        return result
    
    def remove_manager(self, manager_id: str) -> bool:
        """
        Remove a manager from the registry.
        
        Args:
            manager_id: Unique identifier for the manager
            
        Returns:
            True if manager was removed, False if not found
        """
        if manager_id in self._managers:
            del self._managers[manager_id]
            return True
        return False
    
    @abstractmethod
    async def _create_manager(self, manager_id: str, db=None) -> Optional[ManagerType]:
        """
        Abstract method to create a new manager instance.
        Must be implemented by subclasses.
        
        Args:
            manager_id: Unique identifier for the manager
            db: Database session (optional, required for database operations)
            
        Returns:
            New manager instance or None if creation failed
        """
        pass
