"""Vectores en la base de datos: pgvector en PostgreSQL y texto JSON en SQLite, que solo usan los tests."""

import json
import math
from collections.abc import Sequence
from typing import Any

from sqlalchemy import ColumnElement, Float, Text, cast, func
from sqlalchemy.engine import Dialect
from sqlalchemy.types import TypeEngine, UserDefinedType


class Vector(UserDefinedType[Sequence[float]]):
    """Sin medida fija, para poder cambiar de modelo. Por eso no lleva índice: comparar con todos los de un año
    (unos 40.000) cuesta poco más que preguntar al modelo."""

    cache_ok = True

    def get_col_spec(self, **_: Any) -> str:
        return "vector"

    def dialect_impl(self, dialect: Dialect) -> TypeEngine[Any]:
        return super().dialect_impl(dialect)

    def bind_processor(self, dialect: Dialect) -> Any:
        return lambda value: None if value is None else json.dumps(list(value))

    def result_processor(self, dialect: Dialect, coltype: object) -> Any:
        return lambda value: None if value is None else json.loads(value)


def distance(column: Any, vector: Sequence[float], dialect: str) -> ColumnElement[float]:
    """0 si significan lo mismo; cuanto mayor, más distintos (coseno)."""
    if dialect == "postgresql":
        found: ColumnElement[float] = column.op("<=>", return_type=Float())(cast(list(vector), Vector()))
        return found
    return func.mt_distance(cast(column, Text), json.dumps(list(vector)), type_=Float())


def cosine_distance(a: str, b: str) -> float:
    x, y = json.loads(a), json.loads(b)
    size = math.sqrt(sum(v * v for v in x) * sum(v * v for v in y)) or 1.0
    return 1 - sum(p * q for p, q in zip(x, y, strict=True)) / size
