from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest

from tests.conftest import FakeAttr
from trackerkit.contracts.auth import JiraAuthConfig, YandexTrackerAuthConfig
from trackerkit.domain.enums import (
    Provider,
    RelationType,
    TaskField,
    TaskFieldIssueReason,
    TaskPriority,
    TaskWorkType,
)
from trackerkit.domain.models import (
    ConnectionDiagnostic,
    CreateRelationInput,
    CreateTaskInput,
    TaskQuery,
    UpdateTaskInput,
)
from trackerkit.tracker_client import TrackerClient


def _jira_client() -> tuple[TrackerClient, AsyncMock]:
    client = TrackerClient(
        JiraAuthConfig(
            base_url="https://jira.example.com",
            email="user@example.com",
            api_token="token",
        )
    )
    transport = AsyncMock()
    transport.get_connection_diagnostic.return_value = ConnectionDiagnostic(
        provider=Provider.JIRA,
        is_connected=True,
    )
    client._client._transport = transport
    return client, transport


def _jira_issue() -> FakeAttr:
    user = FakeAttr(accountId="acc-1", displayName="Alice")
    return FakeAttr(
        id="10001",
        key="PROJ-1",
        permalink=lambda: "https://jira.example.com/browse/PROJ-1",
        fields=FakeAttr(
            summary="Demo issue",
            description="Body",
            project=FakeAttr(id="proj-1"),
            status=FakeAttr(
                id="open",
                name="Open",
                statusCategory=FakeAttr(name="todo"),
            ),
            assignee=user,
            reporter=user,
            created="2026-01-01T10:00:00.000+0000",
            updated="2026-01-02T10:00:00.000+0000",
            duedate=None,
            priority=FakeAttr(name="Medium"),
            issuetype=FakeAttr(name="Task"),
        ),
    )


def _yandex_client() -> tuple[TrackerClient, AsyncMock]:
    client = TrackerClient(YandexTrackerAuthConfig(token="token", org_id="org"))
    transport = AsyncMock()
    transport.get_connection_diagnostic.return_value = ConnectionDiagnostic(
        provider=Provider.YANDEX_TRACKER,
        is_connected=True,
    )
    client._client._transport = transport
    return client, transport


def _yandex_issue() -> FakeAttr:
    issue = FakeAttr(
        id="10001",
        key="QUEUE-1",
        summary="Demo issue",
        description="Body",
        queue=FakeAttr(key="QUEUE"),
        status=FakeAttr(key="open", display="Open"),
        statusType="todo",
        priority=FakeAttr(key="normal"),
        type=FakeAttr(key="task"),
        assignee=None,
        createdBy=FakeAttr(uid=1, login="alice", display="Alice"),
        createdAt="2026-01-01T10:00:00Z",
        updatedAt="2026-01-02T10:00:00Z",
        start=None,
        deadline=None,
    )
    issue._data["self"] = "https://tracker.example.com/QUEUE-1"
    return issue


@pytest.mark.asyncio
async def test_jira_task_write_payloads_match_legacy_contract() -> None:
    client, transport = _jira_client()
    issue = _jira_issue()
    transport.create_issue.return_value = issue
    transport.get_issue.return_value = issue

    created = await client.create_task(
        CreateTaskInput(title="Demo issue", description="Body", project_id="proj-1")
    )
    transport.update_issue_fields.side_effect = lambda issue, fields: setattr(
        issue.fields,
        "summary",
        fields["summary"],
    )
    updated = await client.update_task("10001", UpdateTaskInput(title="Updated"))
    await client.delete_task("10001")

    assert created.task.id == "10001"
    assert created.ignored_fields == ()
    assert updated.task.title == "Updated"
    assert updated.ignored_fields == ()
    transport.create_issue.assert_awaited_once_with(
        {
            "project": "proj-1",
            "issuetype": {"name": "Task"},
            "summary": "Demo issue",
            "description": "Body",
        }
    )
    transport.update_issue_fields.assert_awaited_once_with(
        issue,
        {"summary": "Updated"},
    )
    transport.delete_issue_by_id.assert_awaited_once_with("10001")


@pytest.mark.asyncio
async def test_yandex_task_write_payloads_match_legacy_contract() -> None:
    client, transport = _yandex_client()
    issue = _yandex_issue()
    transport.create_issue.return_value = issue
    transport.get_issue.return_value = issue

    created = await client.create_task(
        CreateTaskInput(title="Demo issue", description="Body", project_id="QUEUE")
    )
    transport.update_issue.side_effect = lambda issue, data: setattr(
        issue,
        "summary",
        data["summary"],
    )
    updated = await client.update_task("10001", UpdateTaskInput(title="Updated"))

    assert created.task.id == "10001"
    assert created.ignored_fields == ()
    assert updated.task.title == "Updated"
    assert updated.ignored_fields == ()
    transport.create_issue.assert_awaited_once_with(
        {
            "queue": "QUEUE",
            "summary": "Demo issue",
            "description": "Body",
        }
    )
    transport.update_issue.assert_awaited_once_with(issue, {"summary": "Updated"})


@pytest.mark.asyncio
async def test_jira_list_preserves_jql_and_applies_limit() -> None:
    client, transport = _jira_client()
    transport.search_issues.return_value = [_jira_issue()]

    tasks = await client.list_tasks(TaskQuery(project_id="proj-1", limit=25))

    assert [task.id for task in tasks] == ["10001"]
    call = transport.search_issues.await_args
    assert call.args[0] == 'project = "proj-1" ORDER BY updated DESC'
    assert call.args[1].startswith("summary,description,project")
    assert call.args[2] == 25
    assert call.kwargs == {"bounded": True}


@pytest.mark.asyncio
async def test_yandex_list_preserves_queue_scope_and_applies_limit() -> None:
    client, transport = _yandex_client()
    transport.find_issues.return_value = [_yandex_issue()]
    transport.count_issues.return_value = 1

    tasks = await client.list_tasks(TaskQuery(project_id="QUEUE", limit=25))
    count = await client.count_tasks(TaskQuery(project_id="QUEUE"))

    assert [task.id for task in tasks] == ["10001"]
    assert count.value == 1 and count.is_exact
    list_call = transport.find_issues.await_args
    assert 'Queue: "QUEUE"' in list_call.args[0]
    assert list_call.args[1] == 100
    assert list_call.kwargs == {"limit": 25}
    count_call = transport.count_issues.await_args
    assert 'Queue: "QUEUE"' in count_call.args[0]


@pytest.mark.asyncio
async def test_jira_blocks_direction_matches_legacy_contract() -> None:
    client, transport = _jira_client()
    transport.create_issue_link.return_value = "link-1"

    relation = await client.create_relation(
        CreateRelationInput(
            source_task_id="10001",
            target_task_id="10002",
            relation_type=RelationType.BLOCKS,
        )
    )
    await client.delete_relation(relation.id)

    assert relation.source_task_id == "10001"
    assert relation.target_task_id == "10002"
    transport.create_issue_link.assert_awaited_once_with(
        "Blocks",
        "10001",
        "10002",
    )
    transport.delete_issue_link.assert_awaited_once_with("link-1")


@pytest.mark.asyncio
async def test_yandex_blocks_direction_matches_legacy_contract() -> None:
    client, transport = _yandex_client()
    issue = _yandex_issue()
    transport.get_issue.return_value = issue
    transport.create_issue_link.return_value = FakeAttr(id="link-1")

    relation = await client.create_relation(
        CreateRelationInput(
            source_task_id="10001",
            target_task_id="10002",
            relation_type=RelationType.BLOCKS,
        )
    )
    await client.delete_relation(relation.id)

    assert relation.source_task_id == "10001"
    assert relation.target_task_id == "10002"
    transport.create_issue_link.assert_awaited_once_with(
        issue,
        "is dependent by",
        "10002",
    )
    transport.delete_issue_link.assert_awaited_once_with("10001", "link-1")


@pytest.mark.asyncio
async def test_jira_field_issues_explain_unsupported_and_missing_options() -> None:
    client, transport = _jira_client()
    issue = _jira_issue()
    transport.create_issue.return_value = issue
    transport.get_issue.return_value = issue
    transport.list_priorities.return_value = []
    transport.list_project_issue_types.return_value = []

    result = await client.create_task(
        CreateTaskInput(
            title="Demo issue",
            project_id="proj-1",
            priority=TaskPriority.HIGH,
            work_type=TaskWorkType.BUG,
            start_date=datetime(2026, 1, 1, tzinfo=UTC),
        )
    )

    assert result.ignored_fields == (
        TaskField.PRIORITY,
        TaskField.WORK_TYPE,
        TaskField.START_DATE,
    )
    assert [(issue.field, issue.reason) for issue in result.field_issues] == [
        (TaskField.PRIORITY, TaskFieldIssueReason.OPTION_MISSING),
        (TaskField.WORK_TYPE, TaskFieldIssueReason.OPTION_MISSING),
        (TaskField.START_DATE, TaskFieldIssueReason.UNSUPPORTED),
    ]


@pytest.mark.asyncio
async def test_yandex_field_issues_explain_missing_priority_and_type() -> None:
    client, transport = _yandex_client()
    transport.create_issue.return_value = _yandex_issue()
    transport.list_priorities.return_value = []
    transport.list_queue_issue_types.return_value = []

    result = await client.create_task(
        CreateTaskInput(
            title="Demo issue",
            project_id="QUEUE",
            priority=TaskPriority.HIGH,
            work_type=TaskWorkType.BUG,
        )
    )

    assert result.ignored_fields == (TaskField.PRIORITY, TaskField.WORK_TYPE)
    assert [(issue.field, issue.reason) for issue in result.field_issues] == [
        (TaskField.PRIORITY, TaskFieldIssueReason.OPTION_MISSING),
        (TaskField.WORK_TYPE, TaskFieldIssueReason.OPTION_MISSING),
    ]
