from __future__ import annotations

from enum import Enum
from typing import List, Optional, Union, Literal

from pydantic import BaseModel, Field, RootModel

class BaseModel1(BaseModel):
    class Config:
        use_enum_values = True 
        serialize_by_alias=True


class Type(Enum):
    select = 'select'


class DataType(Enum):
    TEXT = 'TEXT'
    NUMERIC = 'NUMERIC'
    BOOLEAN = 'BOOLEAN'
    DATE = 'DATE'


class From(BaseModel1):
    table: str
    alias: Optional[str] = None


class Type1(Enum):
    inner = 'inner'
    left = 'left'
    right = 'right'
    full = 'full'


class Direction(Enum):
    asc = 'asc'
    desc = 'desc'


class OrderByItem(BaseModel1):
    column: str
    direction: Optional[Direction] = None


class ColumnRef(BaseModel1):
    column: str


class Literal_(BaseModel1):
    value: Optional[Union[str, float, bool,int]]


class Operator(Enum):
    field_ = '+'
    field__1 = '-'
    field__2 = '*'
    field__3 = '/'
    field__4 = '%'


class Operator1(Enum):
    is_null = 'is_null'
    is_not_null = 'is_not_null'


class Operator2(Enum):
    field_ = '='
    field__ = '!='
    field__1 = '<'
    field___1 = '<='
    field__2 = '>'
    field___2 = '>='
    in_ = 'in'


class Operator3(Enum):
    and_ = 'and'
    or_ = 'or'


class Column(BaseModel1):
    expression: Expression
    alias: str
    data_type: DataType


class From1(BaseModel1):
    subquery: SQLCompatibleQuery
    alias: str


class Joins(BaseModel1):
    type: Type1
    table: str
    alias: Optional[str] = None
    subquery: Optional[SQLCompatibleQuery] = None
    on: BooleanOpExpr


class Joins1(BaseModel1):
    type: Type1
    table: Optional[str] = None
    alias: Optional[str] = None
    subquery: SQLCompatibleQuery
    on: BooleanOpExpr


class FunctionExpr(BaseModel1):
    function: str
    args: List[Expression]


class When(BaseModel1):
    when: BooleanOpExpr
    then: Expression


class Case(BaseModel1):
    whens: List[When]
    else_: Optional[Expression] = Field(None, alias='else')


class CaseExpr(BaseModel1):
    case: Case


class BinaryOp(BaseModel1):
    operator: Operator
    left: Expression
    right: Expression


class BinaryOpExpr(BaseModel1):
    binary_op: BinaryOp


class BooleanOp(BaseModel1):
    class Config:
        extra = 'forbid'
        use_enum_values = True 
    operator: Operator1
    left: Expression


class BooleanOp1(BaseModel1):
    class Config:
        extra = 'forbid'
        use_enum_values = True 
    operator: Operator2
    left: Expression
    right: Expression


class BooleanOp2(BaseModel1):
    class Config:
        extra = 'forbid'
        use_enum_values = True 
    operator: Operator3
    conditions: List[BooleanOpExpr]


class BooleanOp3(BaseModel1):
    class Config:
        extra = 'forbid'
        use_enum_values = True 
    operator: Literal['not'] = 'not'
    operand: BooleanOpExpr


class BooleanOpExpr(BaseModel1):
    boolean_op: Union[BooleanOp, BooleanOp1, BooleanOp2, BooleanOp3]

class CastInner(BaseModel1):
    expression: Expression
    to_type: Literal["TEXT", "NUMERIC", "BOOLEAN", "DATE"]

class CastExpr(BaseModel1):
    cast: CastInner 


class Expression(RootModel[Union[
    ColumnRef, Literal_, FunctionExpr, CaseExpr, BinaryOpExpr, BooleanOpExpr, CastExpr
]]):
    pass

## This is pydantic model for JsonEngine's SQL-compatible query structure. Schema for this app.etl_engine.json_engine.JsonEngine.JSON_SCHEMA
class SQLCompatibleQuery(BaseModel1):
    type: Type
    distinct: Optional[bool] = None
    columns: List[Column]
    from_: Union[From, From1] = Field(..., alias='from')
    joins: Optional[List[Union[Joins, Joins1]]] = None
    where: Optional[BooleanOpExpr] = None
    group_by: Optional[List[ColumnRef]] = None
    having: Optional[BooleanOpExpr] = None
    order_by: Optional[List[OrderByItem]] = None
    


Column.model_rebuild()
From1.model_rebuild()
Joins.model_rebuild()
Joins1.model_rebuild()
When.model_rebuild()
BooleanOp2.model_rebuild()
BooleanOp3.model_rebuild()
Expression.model_rebuild()
FunctionExpr.model_rebuild()
CaseExpr.model_rebuild()
BinaryOp.model_rebuild()
BinaryOpExpr.model_rebuild()
BooleanOp.model_rebuild()
BooleanOp1.model_rebuild()
SQLCompatibleQuery.model_rebuild()
Case.model_rebuild()
CaseExpr.model_rebuild()
CastInner.model_rebuild()
CastExpr.model_rebuild()