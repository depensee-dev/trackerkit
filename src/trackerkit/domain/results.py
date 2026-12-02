from collections.abc import Mapping
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict

from trackerkit.domain.enums import TaskField
from trackerkit.domain.errors import TrackerClientError
from trackerkit.domain.models import Relation, Task


class TaskCount(BaseModel):
    model_config = ConfigDict(frozen=True)

    value: int
    is_exact: bool = True


class TaskWriteResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    task: Task
    ignored_fields: tuple[TaskField, ...] = ()


@dataclass(frozen=True, slots=True)
class RelationBatch:
    relations: tuple[Relation, ...]
    failures: Mapping[str, TrackerClientError]
