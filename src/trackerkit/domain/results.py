from collections.abc import Mapping
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict

from trackerkit.domain.enums import TaskField, TaskFieldIssueReason
from trackerkit.domain.errors import TrackerClientError
from trackerkit.domain.models import Relation, Task


class TaskCount(BaseModel):
    model_config = ConfigDict(frozen=True)

    value: int
    is_exact: bool = True


class TaskFieldIssue(BaseModel):
    model_config = ConfigDict(frozen=True)

    field: TaskField
    reason: TaskFieldIssueReason


class TaskWriteResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    task: Task
    ignored_fields: tuple[TaskField, ...] = ()
    field_issues: tuple[TaskFieldIssue, ...] = ()


@dataclass(frozen=True, slots=True)
class RelationBatch:
    relations: tuple[Relation, ...]
    failures: Mapping[str, TrackerClientError]
