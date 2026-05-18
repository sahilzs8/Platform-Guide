import pandas as pd
import os
from app.services.logging_service import get_logger
from jsonschema import validate, ValidationError
from app.schemas.json_query import SQLCompatibleQuery
import duckdb
import logging

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = get_logger(__name__)

class JsonEngine:
    """
    Class to handle json format AST style representation of SQL operations.
    """
    def __init__(self, json_query:SQLCompatibleQuery):
        if isinstance(json_query, SQLCompatibleQuery):
            self.json_query = json_query.model_dump(exclude_none=True, by_alias=True, mode="json")

    
    def to_sql(self) -> str:
        """
        Convert the JSON json_query to an SQL json_query.
        """
        return self.sql
    
    @property
    def sql(self) -> str:
        """
        Property to get the SQL representation of the JSON json_query.
        """
        return self._json_to_sql(self.json_query)
    
    def register(self, tables: dict[str, pd.DataFrame]) -> None:
        """
        Register multiple DataFrames as tables.
        :param tables: dict with table names as keys and DataFrames as values.
        If the table already exists, it will be replaced.
        :return: None
        """
        
        # for table_name, df in tables.items():
        #     df.to_sql(table_name, self._conn, if_exists="replace", index=False)
        #     self._registered_tables.add(table_name)

        
        #duck db
        for table_name, df in tables.items():
            self._conn.register(table_name, df)
        self._registered_tables.update(tables)
            
    
    def exec_query(self) -> pd.DataFrame:
        """
        Execute the SQL query and return the result as a DataFrame.
        :return: DataFrame containing the query results.
        Ensure the dataframes are registered before executing the query using register().
        Call this method within a with statement to ensure proper resource management
        """
        
        logger.info("Executing SQL query: %s", self.sql)
        df = self._conn.execute(self.sql).fetchdf()
        logger.info("Query executed successfully, returning DataFrame")
        
        # Log data types of the result
        logger.info("Result DataFrame data types:")
        for col in df.columns:
            logger.info(f"  {col}: {df.dtypes[col]}")
        
        # Log sample values for amount columns
        amount_cols = [col for col in df.columns if 'amount' in col.lower()]
        if amount_cols and len(df) > 0:
            logger.info("Sample amount column values:")
            for col in amount_cols:
                sample_val = df[col].iloc[0]
                logger.info(f"  {col}: {sample_val} (type: {type(sample_val)})")
        
        return df

    def close(self):
        self._conn.close()


    def __enter__(self):
        """Support for context manager (with statement)"""
        self._conn: duckdb.DuckDBPyConnection = duckdb.connect()
        self._conn.execute("PRAGMA memory_limit='250MB'")
        self._conn.execute("PRAGMA temp_directory='/app/tmp/duckdb'")  # Set temp directory for DuckDB
        self._registered_tables = {}
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Automatically clean up on exit"""
        self.close()

    #Json schema supported by this engine
    JSON_SCHEMA = {
                    "$schema": "http://json-schema.org/draft-07/schema#",
                    "title": "SQLCompatibleQuery",
                    "type": "object",
                    "required": ["type", "columns", "from"],
                    "properties": {
                        "type": {
                        "type": "string",
                        "enum": ["select"]
                        },
                        "distinct": {
                        "type": "boolean"
                        },
                        "columns": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": ["expression","alias","data_type"],
                            "properties": {
                            "expression": { "$ref": "#/definitions/expression" },
                            "alias": { "type": "string" },
                            "data_type": { "type": "string", "enum": ["TEXT","NUMERIC","BOOLEAN","DATE"] }
                            }
                        }
                        },
                        "from": {
                        "oneOf": [
                            {
                            "type": "object",
                            "required": ["table"],
                            "properties": {
                                "table": { "type": "string" },
                                "alias": { "type": "string" }
                            }
                            },
                            {
                            "type": "object",
                            "required": ["subquery", "alias"],
                            "properties": {
                                "subquery": { "$ref": "#" },
                                "alias": { "type": "string" }
                            }
                            }
                        ]
                        },
                        "joins": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": ["type", "on"],
                            "properties": {
                            "type": {
                                "type": "string",
                                "enum": ["inner", "left", "right", "full"]
                            },
                            "table": { "type": "string" },
                            "alias": { "type": "string" },
                            "subquery": { "$ref": "#" },
                            "on": { "$ref": "#/definitions/booleanOpExpr" }
                            },
                            "oneOf": [
                            { "required": ["table"] },
                            { "required": ["subquery"] }
                            ]
                        }
                        },
                        "where": { "$ref": "#/definitions/booleanOpExpr" },
                        "group_by": {
                        "type": "array",
                        "items": { "$ref": "#/definitions/columnRef" }
                        },
                        "having": { "$ref": "#/definitions/booleanOpExpr" },
                        "order_by": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": ["column"],
                            "properties": {
                            "column": { "type": "string" },
                            "direction": { "type": "string", "enum": ["asc", "desc"] }
                            }
                        }
                        }
                    },
                    "definitions": {
                        "expression": {
                        "oneOf": [
                            { "$ref": "#/definitions/columnRef" },
                            { "$ref": "#/definitions/literal" },
                            { "$ref": "#/definitions/functionExpr" },
                            { "$ref": "#/definitions/caseExpr" },
                            { "$ref": "#/definitions/binaryOpExpr" },
                            { "$ref": "#/definitions/booleanOpExpr" }
                        ]
                        },
                        "columnRef": {
                            "type": "object",
                            "required": ["column"],
                            "properties": {
                                "column": { "type": "string" }
                            }
                        },
                        "literal": {
                            "type": "object",
                            "required": ["value"],
                            "properties": {
                                "value": {
                                "type": ["string", "number", "boolean", "null"]
                                }
                            }
                        },
                        "functionExpr": {
                            "type": "object",
                            "required": ["function", "args"],
                            "properties": {
                                "function": { "type": "string" },
                                "args": {
                                "type": "array",
                                "items": { "$ref": "#/definitions/expression" }
                                }
                            }
                        },
                        "caseExpr": {
                            "type": "object",
                            "required": ["case"],
                            "properties": {
                                "case": {
                                "type": "object",
                                "required": ["whens"],
                                "properties": {
                                    "whens": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "required": ["when", "then"],
                                        "properties": {
                                        "when": { "$ref": "#/definitions/booleanOpExpr" },
                                        "then": { "$ref": "#/definitions/expression" }
                                        }
                                    }
                                    },
                                    "else": { "$ref": "#/definitions/expression" }
                                }
                                }
                            }
                        },
                        "binaryOpExpr": {
                            "type": "object",
                            "required": ["binary_op"],
                            "properties": {
                                "binary_op": {
                                "type": "object",
                                "required": ["operator", "left", "right"],
                                "properties": {
                                    "operator": {
                                    "type": "string",
                                    "enum": ["+", "-", "*", "/", "%"]
                                    },
                                    "left": { "$ref": "#/definitions/expression" },
                                    "right": { "$ref": "#/definitions/expression" }
                                }
                                }
                            }
                        },
                            "booleanOpExpr": {
                                "type": "object",
                                "required": ["boolean_op"],
                                "properties": {
                                    "boolean_op": {
                                    "oneOf": [
                                        {
                                        "type": "object",
                                        "required": ["operator", "left"],
                                        "properties": {
                                            "operator": { "enum": ["is_null", "is_not_null"] },
                                            "left": { "$ref": "#/definitions/expression" }
                                        },
                                        "additionalProperties": False
                                        },
                                        {
                                        "type": "object",
                                        "required": ["operator", "left", "right"],
                                        "properties": {
                                            "operator": {
                                            "enum": ["=", "!=", "<", "<=", ">", ">=", "in"]
                                            },
                                            "left": { "$ref": "#/definitions/expression" },
                                            "right": { "$ref": "#/definitions/expression" }
                                        },
                                        "additionalProperties": False
                                        },
                                        {
                                        "type": "object",
                                        "required": ["operator", "conditions"],
                                        "properties": {
                                            "operator": { "enum": ["and", "or"] },
                                            "conditions": {
                                            "type": "array",
                                            "items": { "$ref": "#/definitions/booleanOpExpr" }
                                            }
                                        },
                                        "additionalProperties": False
                                        },
                                        {
                                        "type": "object",
                                        "required": ["operator", "operand"],
                                        "properties": {
                                            "operator": { "const": "not" },
                                            "operand": { "$ref": "#/definitions/booleanOpExpr" }
                                        },
                                        "additionalProperties": False
                                        }
                                    ]
                                    }
                                }
                            },
                        "castExpr": {
                            "type": "object",
                            "required": ["cast"],
                            "properties": {
                                "cast": {
                                "type": "object",
                                "required": ["expression", "to_type"],
                                "properties": {
                                    "expression": { "$ref": "#/definitions/expression" },
                                    "to_type": { "type": "string", "enum": ["TEXT", "NUMERIC", "BOOLEAN", "DATE"] }
                                }
                                }
                            }
                        }
                    }
                }
    
    @staticmethod
    def validate_json(json_query: dict) -> bool:
        """
        Validate the JSON json_query against the JSON schema.
        :param json_query: The JSON json_query to validate.
        :return: True if valid, raises ValidationError if invalid.
        """
        try:
            validate(instance=json_query, schema=JsonEngine.JSON_SCHEMA)
            return True
        except ValidationError as e:
            logger.error(f"JSON validation error: {e.message}")
            raise e

    @staticmethod
    def _json_to_sql(json_query: dict) -> str:
        """
        Convert the JSON json_query to an SQL json_query.
        """
        sql_parts = []
        sql_parts.append("SELECT")

        if json_query.get("distinct"):
            sql_parts.append("DISTINCT")

        sql_parts.append(", ".join(
            JsonEngine._format_expression(col["expression"]) + (f" AS {col['alias']}" if "alias" in col else "")
            for col in json_query["columns"]
        ))

        sql_parts.append("FROM")
        sql_parts.append(JsonEngine._format_from(json_query["from"]))

        for join in json_query.get("joins", []):
            sql_parts.append(JsonEngine._format_join(join))

        if "where" in json_query:
            sql_parts.append("WHERE")
            sql_parts.append(JsonEngine._format_boolean_expr(json_query["where"]))

        if "group_by" in json_query:
            sql_parts.append("GROUP BY")
            sql_parts.append(", ".join(col["column"] for col in json_query["group_by"]))

        if "having" in json_query:
            sql_parts.append("HAVING")
            sql_parts.append(JsonEngine._format_boolean_expr(json_query["having"]))

        if "order_by" in json_query:
            sql_parts.append("ORDER BY")
            sql_parts.append(", ".join(
                f"{order['column']} {order.get('direction', 'ASC').upper()}"
                for order in json_query["order_by"]
            ))
        return " ".join(sql_parts)

    @staticmethod
    def _format_from(source: dict) -> str:
        if "table" in source:
            return f"{source['table']}" + (f" AS {source['alias']}" if "alias" in source else "")
        elif "subquery" in source:
            return f"({JsonEngine._json_to_sql(source['subquery'])}) AS {source['alias']}"
        raise ValueError("Invalid FROM clause")

    @staticmethod
    def _format_join(join: dict) -> str:
        join_type = join["type"].upper()
        target = (
            f"{join['table']}" + (f" AS {join['alias']}" if "alias" in join else "")
            if "table" in join else
            f"({JsonEngine._json_to_sql(join['subquery'])}) AS {join['alias']}"
        )
        on_clause = JsonEngine._format_boolean_expr(join["on"])
        return f"{join_type} JOIN {target} ON {on_clause}"

    @staticmethod
    def _format_expression(expr: dict) -> str:
        if not expr: # None fields are removed. So when value is set to None then it comes as empty
            return "NULL"
        if "column" in expr:
            return expr["column"]
        if "value" in expr:
            val = expr["value"]
            if isinstance(val, str):
                return f"'{val}'"
            if val is None:
                return "NULL"
            return str(val)
        if "function" in expr:
            args = ", ".join(JsonEngine._format_expression(arg) for arg in expr["args"])
            return f"{expr['function'].upper()}({args})"
        if "case" in expr:
            whens = " ".join(
                f"WHEN {JsonEngine._format_boolean_expr(w['when'])} THEN {JsonEngine._format_expression(w['then'])}"
                for w in expr["case"]["whens"]
            )
            else_part = f" ELSE {JsonEngine._format_expression(expr['case']['else'])}" if "else" in expr["case"] else ""
            return f"(CASE {whens}{else_part} END)"
        if "binary_op" in expr:
            op = expr["binary_op"]
            return f"({JsonEngine._format_expression(op['left'])} {op['operator']} {JsonEngine._format_expression(op['right'])})"
        if "boolean_op" in expr:
            return JsonEngine._format_boolean_expr(expr)
        if "cast" in expr:
            cast = expr["cast"]
            return f"CAST({JsonEngine._format_expression(cast['expression'])} AS {cast['to_type']})"
        raise ValueError(f"Unknown expression: {expr}")

    @staticmethod
    def _format_boolean_expr(expr: dict) -> str:
        op = expr["boolean_op"]
        if op["operator"] in ("=", "!=", "<", "<=", ">", ">=", "in"):
            return f"({JsonEngine._format_expression(op['left'])} {JsonEngine._sql_operator(op['operator'])} {JsonEngine._format_expression(op['right'])})"
        if op["operator"] in ("is_null", "is_not_null"):
            return f"({JsonEngine._format_expression(op['left'])} IS {'NOT ' if op['operator'] == 'is_not_null' else ''}NULL)"
        if op["operator"] == "not":
            return f"(NOT {JsonEngine._format_boolean_expr(op['operand'])})"
        if op["operator"] in ("and", "or"):
            return f"({' {} '.format(op['operator'].upper()).join(JsonEngine._format_boolean_expr(cond) for cond in op['conditions'])})"
        raise ValueError(f"Unknown boolean operator: {op}")

    @staticmethod
    def _sql_operator(op: str) -> str:
        return {
            "=": "=",
            "!=": "!=",
            "<": "<",
            "<=": "<=",
            ">": ">",
            ">=": ">=",
            "in": "IN"
        }[op]