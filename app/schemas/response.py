from typing import Generic, Optional, TypeVar
from pydantic import BaseModel

T = TypeVar("T")


class V2SuccessResponse(BaseModel, Generic[T]):
    is_error: bool = False
    data: Optional[T] = None
