from datetime import UTC, datetime

from trackerkit.domain.enums import TaskField, TaskPriority, TaskState
from trackerkit.domain.models import Status, Task, UpdateTaskInput, User
from trackerkit.domain.task_write import build_task_write_result


def test_update_result_reports_only_requested_unapplied_fields() -> None:
    task = Task(
        id="T-1",
        title="Old",
        description="Body",
        status=Status(id="open", name="Open"),
        state=TaskState.OPEN,
        priority=TaskPriority.HIGH,
        assignee=User(id="alice", display_name="Alice"),
        start_date=datetime(2026, 1, 1, tzinfo=UTC),
    )
    payload = UpdateTaskInput(
        title="New",
        priority=TaskPriority.HIGH,
        state=TaskState.DONE,
        assignee_id=None,
        start_date=datetime(2026, 1, 1, 12, tzinfo=UTC),
        due_date=datetime(2026, 2, 1, tzinfo=UTC),
    )

    result = build_task_write_result(task, payload)

    assert result.ignored_fields == (
        TaskField.TITLE,
        TaskField.ASSIGNEE_ID,
        TaskField.STATE,
        TaskField.DUE_DATE,
    )


def test_update_result_ignores_unprovided_fields() -> None:
    task = Task(id="T-1", title="Old", description="Existing")

    result = build_task_write_result(task, UpdateTaskInput(title="Old"))

    assert result.ignored_fields == ()
