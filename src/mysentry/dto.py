from datetime import datetime
from typing import Any
from uuid import UUID

import msgspec


class BaseStruct(msgspec.Struct):
    def to_dict(self) -> dict[str, Any]:
        return {
            f: getattr(self, f)
            for f in self.__struct_fields__
            if getattr(self, f, None) != msgspec.UNSET
        }


class LogRecordDTO(BaseStruct):
    id: UUID
    timestamp: datetime
    content: str
    project_id: int
