from datetime import datetime
from typing import Any

from trackerkit.contracts.auth import YandexTrackerAuthConfig
from trackerkit.contracts.config import ConnectionOptions, ExecutionOptions, ProviderOptions
from trackerkit.domain.enums import (
    Capability,
    Provider,
    TaskField,
    TaskFieldIssueReason,
    TaskPriority,
    TaskState,
    TaskWorkType,
)
from trackerkit.domain.errors import (
    ConfigurationError,
    ProviderCapabilityError,
    ProviderError,
)
from trackerkit.domain.models import (
    Comment,
    ConnectionDiagnostic,
    CreateCommentInput,
    CreateProjectInput,
    CreateRelationInput,
    CreateTaskInput,
    Project,
    Relation,
    Task,
    TaskQuery,
    UpdateProjectInput,
    UpdateRelationInput,
    UpdateTaskInput,
    Workspace,
)
from trackerkit.domain.results import TaskCount, TaskWriteResult
from trackerkit.domain.task_write import build_task_write_result
from trackerkit.providers.base import BaseTaskTrackerAdapter
from trackerkit.providers.yandex_tracker.config import YandexTrackerOptions
from trackerkit.providers.yandex_tracker.mappers import YandexTrackerMapper
from trackerkit.providers.yandex_tracker.metadata import (
    priority_key,
    status_key_for_state,
    work_type_key,
)
from trackerkit.providers.yandex_tracker.queries import YandexTrackerQueryPolicy
from trackerkit.providers.yandex_tracker.relations import (
    YandexTrackerRelationPolicy,
)
from trackerkit.providers.yandex_tracker.transport import YandexTrackerTransport


class YandexTrackerClient(BaseTaskTrackerAdapter):
    provider = Provider.YANDEX_TRACKER
    provider_name = "Yandex Tracker"
    supported_capabilities = frozenset(
        {
            Capability.LIST_WORKSPACES,
            Capability.GET_PROJECT,
            Capability.LIST_PROJECTS,
            Capability.CREATE_PROJECT,
            Capability.UPDATE_PROJECT,
            Capability.DELETE_PROJECT,
            Capability.GET_TASK,
            Capability.LIST_TASKS,
            Capability.COUNT_TASKS,
            Capability.CREATE_TASK,
            Capability.UPDATE_TASK,
            Capability.LIST_COMMENTS,
            Capability.CREATE_COMMENT,
            Capability.LIST_RELATIONS,
            Capability.LIST_RELATIONS_MANY,
            Capability.CREATE_RELATION,
            Capability.UPDATE_RELATION,
            Capability.DELETE_RELATION,
        }
    )

    def __init__(
        self,
        config: YandexTrackerAuthConfig,
        *,
        options: ProviderOptions | None = None,
        connection: ConnectionOptions | None = None,
        execution: ExecutionOptions | None = None,
    ) -> None:
        if options is not None and not isinstance(options, YandexTrackerOptions):
            raise ConfigurationError("YandexTrackerClient requires YandexTrackerOptions.")
        super().__init__(max_concurrency=1)
        effective_options = options or YandexTrackerOptions()
        workspace_id = str(config.cloud_org_id or config.org_id or "yandex-tracker")
        self._transport = YandexTrackerTransport(config, connection, execution)
        self._mapper = YandexTrackerMapper(workspace_id)
        self._queries = YandexTrackerQueryPolicy()
        self._relations = YandexTrackerRelationPolicy(effective_options.relation_mapping)
        self._priority_keys: set[str] | None = None
        self._issue_type_keys: dict[str, set[str]] = {}

    async def close(self) -> None:
        await self._transport.close()

    async def check_connection(self) -> bool:
        return await self._transport.check_connection()

    async def get_connection_diagnostic(self) -> ConnectionDiagnostic:
        return await self._transport.get_connection_diagnostic()

    async def get_task(self, task_id: str) -> Task:
        issue = await self._transport.get_issue(task_id)
        return self._mapper.to_task(issue)

    async def list_tasks(self, query: TaskQuery | None = None) -> list[Task]:
        params = self._queries.build_issue_search_params(query)
        # Queue scoping is encoded in the query string (``Queue: KEY``) because
        # the SDK's top-level ``queue`` kwarg is ignored by the search endpoint.
        #
        # The Yandex SDK returns a lazy ``PaginatedList``. The transport consumes
        # it inside a worker thread, following every page unless ``query.limit``
        # stops the iterator earlier.
        issues = await self._transport.find_issues(
            params["query"],
            100,
            limit=query.limit if query else None,
        )
        tasks = [self._mapper.to_task(issue) for issue in issues]
        return self._queries.filter_tasks(tasks, query)

    async def count_tasks(self, query: TaskQuery | None = None) -> TaskCount:
        params = self._queries.build_issue_search_params(query)
        # See ``list_tasks``: the queue is part of ``params["query"]``; the
        # ``/issues/_count`` endpoint likewise ignores a top-level ``queue``.
        return TaskCount(value=await self._transport.count_issues(params["query"]))

    async def create_task(self, payload: CreateTaskInput) -> TaskWriteResult:
        if payload.project_id is None:
            raise ProviderCapabilityError(
                "Yandex Tracker task creation requires project_id mapped to queue key."
            )
        data: dict[str, Any] = {
            "queue": payload.project_id,
            "summary": payload.title,
        }
        if payload.description is not None:
            data["description"] = payload.description
        if payload.assignee_id is not None:
            data["assignee"] = payload.assignee_id
        if payload.status_id is not None:
            data["status"] = payload.status_id
        if payload.start_date is not None:
            data["start"] = _date_text(payload.start_date)
        if payload.due_date is not None:
            data["deadline"] = _date_text(payload.due_date)
        reasons: dict[TaskField, TaskFieldIssueReason] = {}
        priority = await self._known_priority(payload.priority)
        if payload.priority is not None and priority is None:
            reasons[TaskField.PRIORITY] = TaskFieldIssueReason.OPTION_MISSING
        if priority is not None:
            data["priority"] = priority
        work_type = await self._known_work_type(payload.project_id, payload.work_type)
        if payload.work_type is not None and work_type is None:
            reasons[TaskField.WORK_TYPE] = TaskFieldIssueReason.OPTION_MISSING
        if work_type is not None:
            data["type"] = work_type
        issue = await self._transport.create_issue(data)
        moved = payload.state is not None and await self._move_to_state(issue, payload.state)
        if payload.state is not None and not moved:
            reasons[TaskField.STATE] = TaskFieldIssueReason.TRANSITION_UNAVAILABLE
        if moved:
            issue = await self._transport.get_issue(str(issue.id))
        return build_task_write_result(
            self._mapper.to_task(issue),
            payload,
            reasons=reasons,
        )

    async def update_task(self, task_id: str, payload: UpdateTaskInput) -> TaskWriteResult:
        issue = await self._transport.get_issue(task_id)
        project_id = str(getattr(getattr(issue, "queue", None), "key", "") or "")
        data: dict[str, Any] = {}
        reasons: dict[TaskField, TaskFieldIssueReason] = {}
        if payload.provides("title") and payload.title is not None:
            data["summary"] = payload.title
        if payload.provides("description"):
            data["description"] = payload.description or ""
        if payload.provides("assignee_id"):
            data["assignee"] = payload.assignee_id
        if payload.provides("status_id") and payload.status_id is not None:
            data["status"] = payload.status_id
        if payload.provides("start_date"):
            data["start"] = _date_text(payload.start_date)
        if payload.provides("due_date"):
            data["deadline"] = _date_text(payload.due_date)
        if payload.provides("priority") and payload.priority is not None:
            priority = await self._known_priority(payload.priority)
            if priority is None:
                reasons[TaskField.PRIORITY] = TaskFieldIssueReason.OPTION_MISSING
            if priority is not None:
                data["priority"] = priority
        if payload.provides("work_type") and payload.work_type is not None:
            work_type = await self._known_work_type(project_id, payload.work_type)
            if work_type is None:
                reasons[TaskField.WORK_TYPE] = TaskFieldIssueReason.OPTION_MISSING
            if work_type is not None:
                data["type"] = work_type
        if data:
            await self._transport.update_issue(issue, data)
        moved = payload.state is not None and await self._move_to_state(issue, payload.state)
        if payload.state is not None and not moved:
            reasons[TaskField.STATE] = TaskFieldIssueReason.TRANSITION_UNAVAILABLE
        if data or moved:
            issue = await self._transport.get_issue(task_id)
        return build_task_write_result(
            self._mapper.to_task(issue),
            payload,
            reasons=reasons,
        )

    async def delete_task(self, task_id: str) -> None:
        raise ProviderCapabilityError(
            "Yandex Tracker does not support direct issue deletion via this adapter. "
            "Close or move the issue instead, or delete the parent queue/project "
            "when the workflow allows it."
        )

    async def list_comments(self, task_id: str) -> list[Comment]:
        issue = await self._transport.get_issue(task_id)
        comments = await self._transport.list_comments(issue)
        return [self._mapper.to_comment(task_id, comment) for comment in comments]

    async def create_comment(self, payload: CreateCommentInput) -> Comment:
        issue = await self._transport.get_issue(payload.task_id)
        comment = await self._transport.create_comment(issue, payload.body)
        return self._mapper.to_comment(payload.task_id, comment)

    async def _move_to_state(self, issue: Any, state: TaskState) -> bool:
        transitions = await self._transport.list_transitions(issue)
        keyed = [
            (key, transition)
            for transition in transitions
            if (key := _record_key(getattr(transition, "to", None)))
        ]
        match = status_key_for_state([key for key, _ in keyed], state)
        if match is None:
            return False
        for key, transition in keyed:
            if key == match:
                await self._transport.execute_transition(issue, transition)
                return True
        return False

    async def _known_priority(self, priority: TaskPriority | None) -> str | None:
        if priority is None:
            return None
        key = priority_key(priority)
        if key.casefold() not in await self._load_priority_keys():
            return None
        return key

    async def _known_work_type(
        self,
        project_id: str,
        work_type: TaskWorkType | None,
    ) -> str | None:
        if work_type is None or not project_id:
            return None
        key = work_type_key(work_type)
        if key.casefold() not in await self._load_issue_type_keys(project_id):
            return None
        return key

    async def _load_priority_keys(self) -> set[str]:
        if self._priority_keys is not None:
            return self._priority_keys
        priorities = await self._transport.list_priorities()
        self._priority_keys = {key.casefold() for item in priorities if (key := _record_key(item))}
        return self._priority_keys

    async def _load_issue_type_keys(self, project_id: str) -> set[str]:
        cached = self._issue_type_keys.get(project_id)
        if cached is not None:
            return cached
        issue_types = await self._transport.list_queue_issue_types(project_id)
        keys = {key.casefold() for item in issue_types if (key := _record_key(item))}
        self._issue_type_keys[project_id] = keys
        return keys

    async def list_workspaces(self) -> list[Workspace]:
        return [self._mapper.to_workspace()]

    async def get_project(self, project_id: str) -> Project:
        queue = await self._transport.get_queue(project_id)
        return self._mapper.to_project(queue)

    async def list_projects(self, workspace_id: str | None = None) -> list[Project]:
        if workspace_id is not None and workspace_id != self._mapper.to_workspace().id:
            return []
        queues = await self._transport.list_queues()
        return [self._mapper.to_project(queue) for queue in queues]

    def _build_issue_types_config(self, queue: Any) -> list[dict[str, str]]:
        workflows = getattr(queue, "workflows", {}) or {}
        workflow_key = next(iter(workflows.keys()), None)
        if workflow_key is None:
            raise ProviderCapabilityError(
                "Yandex Tracker queue creation requires a workflow template."
            )

        issue_types = workflows.get(workflow_key) or []
        configs: list[dict[str, str]] = []
        for issue_type in issue_types:
            issue_type_key = getattr(issue_type, "key", None)
            if issue_type_key is not None:
                configs.append(
                    {
                        "issueType": str(issue_type_key),
                        "workflow": str(workflow_key),
                    }
                )

        if not configs:
            raise ProviderCapabilityError(
                "Yandex Tracker queue creation requires at least one issue type in workflow config."
            )
        return configs

    async def create_project(self, payload: CreateProjectInput) -> Project:
        if payload.key is None:
            raise ProviderCapabilityError(
                "Yandex Tracker project creation requires key mapped to queue key."
            )
        existing_queues = await self._transport.list_queues()
        if not existing_queues:
            raise ProviderCapabilityError(
                "Yandex Tracker project creation requires at least one existing queue "
                "to derive default workflow settings in this adapter."
            )

        template_queue = existing_queues[0]
        current_user = await self._transport.get_current_user()
        default_type = getattr(getattr(template_queue, "defaultType", None), "key", None)
        default_priority = getattr(
            getattr(template_queue, "defaultPriority", None),
            "key",
            None,
        )
        lead = getattr(current_user, "login", None)

        if default_type is None or default_priority is None or lead is None:
            raise ProviderCapabilityError(
                "Yandex Tracker queue creation requires lead, defaultType, and defaultPriority."
            )

        queue_payload = {
            "key": payload.key,
            "name": payload.name,
            "description": payload.description,
            "lead": str(lead),
            "defaultType": str(default_type),
            "defaultPriority": str(default_priority),
            "issueTypesConfig": self._build_issue_types_config(template_queue),
        }
        try:
            queue = await self._transport.create_queue(queue_payload)
        except ProviderError as error:
            message = str(error)
            if any(
                token in message
                for token in (
                    "defaultPriority",
                    "defaultType",
                    "issueTypesConfig",
                    "lead",
                    "/v2/workflows/",
                )
            ):
                raise ProviderCapabilityError(
                    "Yandex Tracker queue creation requires additional queue settings "
                    "(lead, defaultType, defaultPriority, issueTypesConfig/workflow) "
                    "and corresponding permissions for the current account."
                ) from error
            raise
        return self._mapper.to_project(queue)

    async def update_project(
        self,
        project_id: str,
        payload: UpdateProjectInput,
    ) -> Project:
        if payload.key is not None and payload.key != project_id:
            raise ProviderCapabilityError(
                "Yandex Tracker does not support queue key change in this adapter."
            )
        queue = await self._transport.get_queue(project_id)
        data: dict[str, Any] = {}
        if payload.name is not None:
            data["name"] = payload.name
        if payload.description is not None:
            data["description"] = payload.description
        if data:
            await self._transport.update_queue(queue, data)
        return self._mapper.to_project(queue)

    async def delete_project(self, project_id: str) -> None:
        queue = await self._transport.get_queue(project_id)
        await self._transport.delete_queue(queue)

    async def list_relations(self, task_id: str) -> list[Relation]:
        issue = await self._transport.get_issue(task_id)
        links = await self._transport.get_issue_links(issue)
        return self._relations.list_relations(issue, links)

    async def create_relation(self, payload: CreateRelationInput) -> Relation:
        relationship = self._relations.get_create_relationship(payload.relation_type)
        if relationship is None:
            raise ProviderCapabilityError(
                f"Yandex Tracker relation type '{payload.relation_type.value}' is not configured."
            )
        source_issue = await self._transport.get_issue(payload.source_task_id)
        link = await self._transport.create_issue_link(
            source_issue,
            relationship,
            payload.target_task_id,
        )
        return self._relations.build_created_relation(str(link.id), payload)

    async def update_relation(
        self,
        relation_id: str,
        payload: UpdateRelationInput,
    ) -> Relation:
        return await self._replace_relation(relation_id, payload)

    async def delete_relation(self, relation_id: str) -> None:
        parsed_relation_id = self._relations.split_relation_id(relation_id)
        if parsed_relation_id is None:
            await self._transport.delete_link(relation_id)
            return
        issue_id, link_id = parsed_relation_id
        await self._transport.delete_issue_link(issue_id, link_id)


def _date_text(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.date().isoformat()


def _record_key(value: Any) -> str | None:
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, dict):
        for name in ("key", "id", "name"):
            item = value.get(name)
            if item:
                return str(item)
        return None
    for name in ("key", "id", "name"):
        item = getattr(value, name, None)
        if item:
            return str(item)
    return None
