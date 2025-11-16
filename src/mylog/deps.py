from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime  # noqa: TC003
from enum import Enum

from advanced_alchemy.filters import (
    BeforeAfter,
    LimitOffset,
    ModelT,
    StatementFilter,
    StatementTypeT,
)
from litestar.exceptions import ValidationException
from litestar.params import Parameter
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import JSONB


class JSONBComparatorEnum(str, Enum):
    # default GIN
    has_key = "has_key"
    """jsonb ? text -> boolean"""
    has_any = "has_any"
    """jsonb ?| text[] -> boolean"""
    has_all = "has_all"
    """jsonb ?& text[] -> boolean"""

    # default GIN, GIN with jsonb_path_ops
    contained_by = "contained_by"
    """jsonb <@ jsonb -> boolean"""
    contains = "contains"
    """jsonb @> jsonb -> boolean"""
    path_exists = "path_exists"
    """jsonb @? jsonpath -> boolean"""
    path_match = "path_match"
    """jsonb @@ jsonpath -> boolean"""


@dataclass
class JSONBFilter(StatementFilter):
    field_name: str
    comparator: JSONBComparatorEnum | None
    argument: str | None

    def append_to_statement(
        self, statement: StatementTypeT, model: type[ModelT]
    ) -> StatementTypeT:
        if self.comparator is None and self.argument:
            msg = "both 'comp' and 'argument' should be present or not present at the same time"
            raise ValidationException(msg)

        jsonb = model.__table__.c[self.field_name]
        comper = JSONB.Comparator(jsonb)
        arg = self.argument
        match self.comparator:
            case JSONBComparatorEnum.has_key:
                statement = statement.where(comper.has_key(arg))
            case JSONBComparatorEnum.has_any:
                statement = statement.where(comper.has_any(func.string_to_array(arg, ",")))
            case JSONBComparatorEnum.has_all:
                statement = statement.where(comper.has_all(func.string_to_array(arg, ",")))
            case JSONBComparatorEnum.contained_by:
                statement = statement.where(comper.contained_by(func.jsonb(arg)))
            case JSONBComparatorEnum.contains:
                statement = statement.where(comper.contains(func.jsonb(arg)))
            case JSONBComparatorEnum.path_exists:
                statement = statement.where(comper.path_exists(func.jsonpath(arg)))
            case JSONBComparatorEnum.path_match:
                statement = statement.where(comper.path_match(func.jsonpath(arg)))
        return statement


async def provide_pagination_filter(
    current_page: int = Parameter(query="current_page", ge=1, default=1, required=False),
    page_size: int = Parameter(query="page_size", ge=1, default=100, required=False),
) -> LimitOffset:
    return LimitOffset(page_size, page_size * (current_page - 1))


async def provide_timestamp_filter(
    start: datetime | None = Parameter(query="ts_start", default=None, required=False),
    end: datetime | None = Parameter(query="ts_end", default=None, required=False),
) -> BeforeAfter:
    return BeforeAfter("timestamp", end, start)


async def provide_jsonb_filter(
    json_comparator: JSONBComparatorEnum | None = Parameter(
        query="json_comparator", default=None, required=False
    ),
    json_comp_arg: str | None = Parameter(query="json_comp_arg", default=None, required=False),
) -> JSONBFilter:
    return JSONBFilter("content", json_comparator, json_comp_arg)
