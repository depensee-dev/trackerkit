from collections.abc import Mapping
from datetime import datetime

from trackerkit.domain.enums import TaskField, TaskFieldIssueReason
from trackerkit.domain.models import CreateTaskInput, Task, UpdateTaskInput
from trackerkit.domain.results import TaskFieldIssue, TaskWriteResult


def build_task_write_result(
    task: Task,
    payload: CreateTaskInput | UpdateTaskInput,
    *,
    reasons: Mapping[TaskField, TaskFieldIssueReason] | None = None,
) -> TaskWriteResult:
    ignored: list[TaskField] = []

    def check(provided: bool, field: TaskField, applied: bool) -> None:
        if provided and not applied:
            ignored.append(field)

    check(payload.title is not None, TaskField.TITLE, task.title == payload.title)
    check(
        _provides(payload, "description"),
        TaskField.DESCRIPTION,
        (task.description or "") == (payload.description or ""),
    )
    check(
        _provides(payload, "assignee_id"),
        TaskField.ASSIGNEE_ID,
        _assignee_matches(task, payload.assignee_id),
    )
    check(
        payload.status_id is not None,
        TaskField.STATUS_ID,
        task.status is not None and task.status.id == payload.status_id,
    )
    check(payload.state is not None, TaskField.STATE, task.state == payload.state)
    check(
        _provides(payload, "priority"),
        TaskField.PRIORITY,
        task.priority == payload.priority,
    )
    check(
        _provides(payload, "work_type"),
        TaskField.WORK_TYPE,
        task.work_type == payload.work_type,
    )
    check(
        _provides(payload, "start_date"),
        TaskField.START_DATE,
        _dates_match(task.start_date, payload.start_date),
    )
    check(
        _provides(payload, "due_date"),
        TaskField.DUE_DATE,
        _dates_match(task.due_date, payload.due_date),
    )
    resolved_reasons = reasons or {}
    field_issues = tuple(
        TaskFieldIssue(
            field=field,
            reason=resolved_reasons.get(field, TaskFieldIssueReason.NOT_APPLIED),
        )
        for field in ignored
    )
    return TaskWriteResult(
        task=task,
        ignored_fields=tuple(ignored),
        field_issues=field_issues,
    )


def _provides(payload: CreateTaskInput | UpdateTaskInput, field: str) -> bool:
    if isinstance(payload, UpdateTaskInput):
        return payload.provides(field)
    return getattr(payload, field) is not None


def _assignee_matches(task: Task, assignee_id: str | None) -> bool:
    if assignee_id is None:
        return task.assignee is None
    return task.assignee is not None and task.assignee.id == assignee_id


def _dates_match(actual: datetime | None, expected: datetime | None) -> bool:
    if actual is None or expected is None:
        return actual is None and expected is None
    return actual.date() == expected.date()
