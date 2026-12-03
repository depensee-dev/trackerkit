import asyncio
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

from trackerkit.contracts.auth import GitHubAuthConfig
from trackerkit.contracts.config import ConnectionOptions, ExecutionOptions, ProviderOptions
from trackerkit.domain.enums import (
    Capability,
    Provider,
    RelationType,
    TaskField,
    TaskFieldIssueReason,
)
from trackerkit.domain.errors import ConfigurationError, ProviderCapabilityError, ProviderError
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
from trackerkit.providers.github.config import GitHubOptions
from trackerkit.providers.github.errors import GitHubForbiddenError, GitHubNotFoundError
from trackerkit.providers.github.fields import GitHubIssueCatalog, build_catalog
from trackerkit.providers.github.identifiers import GitHubTaskHandle
from trackerkit.providers.github.mappers import GitHubMapper
from trackerkit.providers.github.queries import GitHubQueryBuilder
from trackerkit.providers.github.relations import GitHubRelationPolicy
from trackerkit.providers.github.transport import GitHubTransport


class GitHubClient(BaseTaskTrackerAdapter):
    provider = Provider.GITHUB
    provider_name = "GitHub"
    supported_capabilities = frozenset(
        {
            Capability.LIST_WORKSPACES,
            Capability.GET_PROJECT,
            Capability.LIST_PROJECTS,
            Capability.GET_TASK,
            Capability.LIST_TASKS,
            Capability.COUNT_TASKS,
            Capability.CREATE_TASK,
            Capability.UPDATE_TASK,
            Capability.DELETE_TASK,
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
        config: GitHubAuthConfig,
        *,
        options: ProviderOptions | None = None,
        connection: ConnectionOptions | None = None,
        execution: ExecutionOptions | None = None,
    ) -> None:
        if options is not None and not isinstance(options, GitHubOptions):
            raise ConfigurationError("GitHubClient requires GitHubOptions.")
        effective_execution = execution or ExecutionOptions()
        super().__init__(max_concurrency=effective_execution.max_concurrency or 10)
        self._transport = GitHubTransport(config, connection, effective_execution)
        self._mapper = GitHubMapper()
        self._queries = GitHubQueryBuilder()
        self._relations = GitHubRelationPolicy()
        self._repository_cache: dict[str, dict[str, Any]] = {}
        self._catalog_cache: dict[str, GitHubIssueCatalog] = {}

    async def check_connection(self) -> bool:
        return await self._transport.check_connection()

    async def get_connection_diagnostic(self) -> ConnectionDiagnostic:
        return await self._transport.get_connection_diagnostic()

    async def close(self) -> None:
        await self._transport.close()

    def _cache_repository(self, repository: dict[str, Any]) -> dict[str, Any]:
        self._repository_cache[str(repository["id"])] = repository
        self._repository_cache[str(repository["full_name"]).casefold()] = repository
        return repository

    async def _get_repository(self, project_id: str) -> dict[str, Any]:
        if not project_id.isdigit():
            raise ProviderError("GitHub project_id must be a numeric repository id.")
        cached = self._repository_cache.get(project_id)
        if cached is not None:
            return cached
        repository = await self._transport.get_repository_by_id(int(project_id))
        return self._cache_repository(repository)

    @staticmethod
    def _issue_repository_full_name(issue: dict[str, Any]) -> str | None:
        for key in ("repository_url", "url"):
            value = issue.get(key)
            if not isinstance(value, str):
                continue
            parts = [part for part in urlparse(value).path.split("/") if part]
            try:
                index = parts.index("repos")
                return f"{parts[index + 1]}/{parts[index + 2]}"
            except (ValueError, IndexError):
                continue
        return None

    async def _repository_for_issue(
        self,
        issue: dict[str, Any],
        default_repository: dict[str, Any],
    ) -> dict[str, Any]:
        embedded = issue.get("repository")
        if isinstance(embedded, dict) and embedded.get("id") is not None:
            return self._cache_repository(embedded)
        full_name = self._issue_repository_full_name(issue)
        if full_name is None:
            raise ProviderError("GitHub issue response does not identify its repository.")
        if full_name.casefold() == str(default_repository["full_name"]).casefold():
            return default_repository
        cached = self._repository_cache.get(full_name.casefold())
        if cached is not None:
            return cached
        repository = await self._transport.get_repository(full_name)
        return self._cache_repository(repository)

    async def _task_id_for_issue(
        self,
        issue: dict[str, Any],
        default_repository: dict[str, Any],
    ) -> str:
        repository = await self._repository_for_issue(issue, default_repository)
        return self._mapper.task_id(issue, repository)

    async def _read_issue(
        self,
        handle: GitHubTaskHandle,
        *,
        include_field_values: bool = True,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        repository = await self._get_repository(str(handle.repository_id))
        issue = await self._transport.get_issue(repository, handle.issue_number)
        if int(issue.get("id", 0)) != handle.issue_id:
            raise ProviderError("GitHub task id does not match the issue returned by the API.")
        if include_field_values:
            issue = await self._with_field_values(repository, handle.issue_number, issue)
        return issue, repository

    @staticmethod
    def _require_project_id(project_id: str | None) -> str:
        if project_id is None:
            raise ProviderCapabilityError(
                "GitHub task operations require project_id mapped to a repository id."
            )
        return project_id

    async def get_task(self, task_id: str) -> Task:
        issue, repository = await self._read_issue(GitHubTaskHandle.parse(task_id))
        return self._mapper.to_task(issue, repository)

    async def list_tasks(self, query: TaskQuery | None = None) -> list[Task]:
        effective_query = query or TaskQuery()
        project_id = self._require_project_id(effective_query.project_id)
        params = self._queries.build_issue_params(effective_query)
        repository = await self._get_repository(project_id)
        issues = await self._transport.list_issues(
            repository,
            params,
            effective_query.limit,
        )
        return [self._mapper.to_task(issue, repository) for issue in issues]

    async def count_tasks(self, query: TaskQuery | None = None) -> TaskCount:
        effective_query = query or TaskQuery()
        project_id = self._require_project_id(effective_query.project_id)
        repository = await self._get_repository(project_id)
        search_query = self._queries.build_search_query(
            str(repository["full_name"]),
            effective_query,
        )
        return TaskCount(value=await self._transport.count_issues(search_query))

    async def create_task(self, payload: CreateTaskInput) -> TaskWriteResult:
        project_id = self._require_project_id(payload.project_id)
        repository = await self._get_repository(project_id)
        catalog = await self._catalog_for(repository, payload)
        data: dict[str, Any] = {"title": payload.title}
        if payload.description is not None:
            data["body"] = payload.description
        if payload.assignee_id is not None:
            data["assignees"] = [payload.assignee_id]
        type_name = catalog.type_name(payload.work_type) if payload.work_type else None
        if type_name is not None:
            data["type"] = type_name
        issue = await self._transport.create_issue(repository, data)
        number = int(issue["number"])
        issue_state_value = self._queries.resolve_issue_state(payload.status_id, payload.state)
        if issue_state_value == "closed":
            issue = await self._transport.update_issue(
                repository,
                number,
                {"state": "closed"},
            )
        field_values = await self._write_issue_fields(repository, number, catalog, payload)
        if field_values is not None:
            issue = await self._transport.get_issue(repository, number)
            issue = {**issue, "issue_field_values": field_values}
        issue = await self._with_field_values(repository, number, issue)
        return build_task_write_result(
            self._mapper.to_task(issue, repository),
            payload,
            reasons=self._metadata_issue_reasons(catalog, payload),
        )

    async def update_task(self, task_id: str, payload: UpdateTaskInput) -> TaskWriteResult:
        handle = GitHubTaskHandle.parse(task_id)
        issue, repository = await self._read_issue(handle, include_field_values=False)
        catalog = await self._catalog_for(repository, payload)
        data: dict[str, Any] = {}
        if payload.provides("title") and payload.title is not None:
            data["title"] = payload.title
        if payload.provides("description"):
            data["body"] = payload.description
        if payload.provides("assignee_id"):
            data["assignees"] = [payload.assignee_id] if payload.assignee_id is not None else []
        issue_state_value = self._issue_state_update(payload)
        if issue_state_value is not None:
            data["state"] = issue_state_value
        if payload.provides("work_type"):
            if payload.work_type is None and catalog.type_names:
                data["type"] = None
            elif payload.work_type is not None:
                type_name = catalog.type_name(payload.work_type)
                if type_name is not None:
                    data["type"] = type_name
        if data:
            issue = await self._transport.update_issue(
                repository,
                handle.issue_number,
                data,
            )
        field_values = await self._write_issue_fields(
            repository, handle.issue_number, catalog, payload
        )
        if field_values is not None:
            if data:
                issue = await self._transport.get_issue(repository, handle.issue_number)
            issue = {**issue, "issue_field_values": field_values}
        issue = await self._with_field_values(repository, handle.issue_number, issue)
        return build_task_write_result(
            self._mapper.to_task(issue, repository),
            payload,
            reasons=self._metadata_issue_reasons(catalog, payload),
        )

    async def delete_task(self, task_id: str) -> None:
        handle = GitHubTaskHandle.parse(task_id)
        repository = await self._get_repository(str(handle.repository_id))
        issue = await self._transport.get_issue(repository, handle.issue_number)
        if int(issue.get("id", 0)) != handle.issue_id:
            raise ProviderError("GitHub task id does not match the issue returned by the API.")
        node_id = issue.get("node_id")
        if not isinstance(node_id, str) or not node_id:
            raise ProviderError("GitHub issue response does not include node_id.")
        await self._transport.delete_issue(node_id)

    async def list_comments(self, task_id: str) -> list[Comment]:
        handle = GitHubTaskHandle.parse(task_id)
        repository = await self._get_repository(str(handle.repository_id))
        comments = await self._transport.list_comments(repository, handle.issue_number)
        return [self._mapper.to_comment(task_id, comment) for comment in comments]

    async def create_comment(self, payload: CreateCommentInput) -> Comment:
        handle = GitHubTaskHandle.parse(payload.task_id)
        repository = await self._get_repository(str(handle.repository_id))
        comment = await self._transport.create_comment(
            repository,
            handle.issue_number,
            payload.body,
        )
        return self._mapper.to_comment(payload.task_id, comment)

    async def _with_field_values(
        self,
        repository: dict[str, Any],
        issue_number: int,
        issue: dict[str, Any],
    ) -> dict[str, Any]:
        if "issue_field_values" in issue:
            return issue
        try:
            values = await self._transport.list_issue_field_values(repository, issue_number)
        except (GitHubNotFoundError, GitHubForbiddenError):
            return issue
        return {**issue, "issue_field_values": values}

    def _issue_state_update(self, payload: UpdateTaskInput) -> str | None:
        if payload.provides("state") or payload.provides("status_id"):
            return self._queries.resolve_issue_state(payload.status_id, payload.state)
        return None

    async def _catalog_for(
        self,
        repository: dict[str, Any],
        payload: CreateTaskInput | UpdateTaskInput,
    ) -> GitHubIssueCatalog:
        if not _metadata_requested(payload):
            return GitHubIssueCatalog()
        repository_id = str(repository["id"])
        cached = self._catalog_cache.get(repository_id)
        if cached is not None:
            return cached
        issue_types, issue_fields = await asyncio.gather(
            self._transport.list_issue_types(repository),
            self._transport.list_issue_fields(repository),
        )
        catalog = build_catalog(issue_types, issue_fields)
        self._catalog_cache[repository_id] = catalog
        return catalog

    @staticmethod
    def _metadata_issue_reasons(
        catalog: GitHubIssueCatalog,
        payload: CreateTaskInput | UpdateTaskInput,
    ) -> dict[TaskField, TaskFieldIssueReason]:
        reasons: dict[TaskField, TaskFieldIssueReason] = {}
        if _metadata_field_requested(payload, "priority"):
            if catalog.priority is None:
                reasons[TaskField.PRIORITY] = TaskFieldIssueReason.FIELD_NOT_FOUND
            elif payload.priority is not None and catalog.priority_option(payload.priority) is None:
                reasons[TaskField.PRIORITY] = TaskFieldIssueReason.OPTION_MISSING
        if _metadata_field_requested(payload, "start_date") and catalog.start_date is None:
            reasons[TaskField.START_DATE] = TaskFieldIssueReason.FIELD_NOT_FOUND
        if _metadata_field_requested(payload, "due_date") and catalog.due_date is None:
            reasons[TaskField.DUE_DATE] = TaskFieldIssueReason.FIELD_NOT_FOUND
        if _metadata_field_requested(payload, "work_type") and (
            (payload.work_type is not None and catalog.type_name(payload.work_type) is None)
            or (payload.work_type is None and not catalog.type_names)
        ):
            reasons[TaskField.WORK_TYPE] = TaskFieldIssueReason.FIELD_NOT_FOUND
        return reasons

    async def _write_issue_fields(
        self,
        repository: dict[str, Any],
        issue_number: int,
        catalog: GitHubIssueCatalog,
        payload: CreateTaskInput | UpdateTaskInput,
    ) -> list[dict[str, Any]] | None:
        values: list[dict[str, Any]] = []
        clears: list[int] = []
        self._collect_field(
            values,
            clears,
            payload,
            "priority",
            catalog.priority.id if catalog.priority else None,
            catalog.priority_option(payload.priority) if payload.priority else None,
        )
        self._collect_field(
            values,
            clears,
            payload,
            "start_date",
            catalog.start_date.id if catalog.start_date else None,
            _date_text(payload.start_date),
        )
        self._collect_field(
            values,
            clears,
            payload,
            "due_date",
            catalog.due_date.id if catalog.due_date else None,
            _date_text(payload.due_date),
        )
        updated_values: list[dict[str, Any]] | None = None
        if values:
            updated_values = await self._transport.add_issue_field_values(
                repository, issue_number, values
            )
        for field_id in clears:
            await self._transport.delete_issue_field_value(repository, issue_number, field_id)
        if clears:
            updated_values = await self._transport.list_issue_field_values(repository, issue_number)
        return updated_values

    @staticmethod
    def _collect_field(
        values: list[dict[str, Any]],
        clears: list[int],
        payload: CreateTaskInput | UpdateTaskInput,
        field_name: str,
        field_id: int | None,
        value: str | None,
    ) -> None:
        if isinstance(payload, UpdateTaskInput):
            if not payload.provides(field_name):
                return
        elif value is None:
            return
        if field_id is None:
            return
        if value is None:
            clears.append(field_id)
            return
        values.append({"field_id": field_id, "value": value})

    async def list_workspaces(self) -> list[Workspace]:
        user, organizations = await asyncio.gather(
            self._transport.get_current_user(),
            self._transport.list_organizations(),
        )
        return [
            self._mapper.to_workspace(user, owner_type="User"),
            *(
                self._mapper.to_workspace(organization, owner_type="Organization")
                for organization in organizations
            ),
        ]

    async def get_project(self, project_id: str) -> Project:
        repository = await self._get_repository(project_id)
        return self._mapper.to_project(repository)

    async def list_projects(self, workspace_id: str | None = None) -> list[Project]:
        repositories = await self._transport.list_repositories()
        for repository in repositories:
            self._cache_repository(repository)
        projects = [self._mapper.to_project(repository) for repository in repositories]
        if workspace_id is not None:
            projects = [project for project in projects if project.workspace_id == workspace_id]
        return projects

    async def create_project(self, payload: CreateProjectInput) -> Project:
        raise self._unsupported("create_project")

    async def update_project(
        self,
        project_id: str,
        payload: UpdateProjectInput,
    ) -> Project:
        raise self._unsupported("update_project")

    async def delete_project(self, project_id: str) -> None:
        raise self._unsupported("delete_project")

    async def list_relations(self, task_id: str) -> list[Relation]:
        handle = GitHubTaskHandle.parse(task_id)
        repository = await self._get_repository(str(handle.repository_id))
        parent, sub_issues, blocked_by, blocking, related = await asyncio.gather(
            self._transport.get_parent_issue(repository, handle.issue_number),
            self._transport.list_sub_issues(repository, handle.issue_number),
            self._transport.list_dependencies(repository, handle.issue_number, "blocked_by"),
            self._transport.list_dependencies(repository, handle.issue_number, "blocking"),
            self._transport.list_related_issues(repository, handle.issue_number),
        )
        linked_issues = [
            issue
            for issue in [parent, *sub_issues, *blocked_by, *blocking, *related]
            if issue is not None
        ]
        unique_issues = {int(issue["id"]): issue for issue in linked_issues}
        linked_task_ids_list = await asyncio.gather(
            *(self._task_id_for_issue(issue, repository) for issue in unique_issues.values())
        )
        linked_task_ids = dict(zip(unique_issues, linked_task_ids_list, strict=True))
        current_task_id = str(handle)
        relations: list[Relation] = []
        if parent is not None:
            relations.append(
                self._relations.build_relation(
                    linked_task_ids[int(parent["id"])],
                    current_task_id,
                    RelationType.CONTAINS,
                )
            )
        for issue in sub_issues:
            relations.append(
                self._relations.build_relation(
                    current_task_id,
                    linked_task_ids[int(issue["id"])],
                    RelationType.CONTAINS,
                )
            )
        for issue in blocked_by:
            relations.append(
                self._relations.build_relation(
                    linked_task_ids[int(issue["id"])],
                    current_task_id,
                    RelationType.BLOCKS,
                )
            )
        for issue in blocking:
            relations.append(
                self._relations.build_relation(
                    current_task_id,
                    linked_task_ids[int(issue["id"])],
                    RelationType.BLOCKS,
                )
            )
        for issue in related:
            relations.append(
                self._relations.build_relation(
                    current_task_id,
                    linked_task_ids[int(issue["id"])],
                    RelationType.RELATES,
                )
            )
        unique_relations = {
            (
                relation.id,
                relation.source_task_id,
                relation.target_task_id,
                relation.relation_type,
            ): relation
            for relation in relations
        }
        return list(unique_relations.values())

    async def create_relation(self, payload: CreateRelationInput) -> Relation:
        relation = self._relations.build_relation(
            payload.source_task_id,
            payload.target_task_id,
            payload.relation_type,
        )
        source = GitHubTaskHandle.parse(relation.source_task_id)
        target = GitHubTaskHandle.parse(relation.target_task_id)
        if relation.relation_type is RelationType.CONTAINS:
            repository = await self._get_repository(str(source.repository_id))
            await self._transport.add_sub_issue(
                repository,
                source.issue_number,
                target.issue_id,
            )
        elif relation.relation_type is RelationType.BLOCKS:
            repository = await self._get_repository(str(target.repository_id))
            await self._transport.add_blocked_by(
                repository,
                target.issue_number,
                source.issue_id,
            )
        else:
            repository = await self._get_repository(str(source.repository_id))
            await self._transport.add_related_issue(
                repository,
                source.issue_number,
                target.issue_id,
            )
        return relation

    async def update_relation(
        self,
        relation_id: str,
        payload: UpdateRelationInput,
    ) -> Relation:
        return await self._replace_relation(relation_id, payload)

    async def delete_relation(self, relation_id: str) -> None:
        relation = self._relations.parse_relation_id(relation_id)
        source = GitHubTaskHandle.parse(relation.source_task_id)
        target = GitHubTaskHandle.parse(relation.target_task_id)
        if relation.relation_type is RelationType.CONTAINS:
            repository = await self._get_repository(str(source.repository_id))
            await self._transport.remove_sub_issue(
                repository,
                source.issue_number,
                target.issue_id,
            )
        elif relation.relation_type is RelationType.BLOCKS:
            repository = await self._get_repository(str(target.repository_id))
            await self._transport.remove_blocked_by(
                repository,
                target.issue_number,
                source.issue_id,
            )
        else:
            repository = await self._get_repository(str(source.repository_id))
            await self._transport.remove_related_issue(
                repository,
                source.issue_number,
                target.issue_id,
            )


_METADATA_FIELDS = ("priority", "work_type", "start_date", "due_date")


def _metadata_requested(payload: CreateTaskInput | UpdateTaskInput) -> bool:
    return any(_metadata_field_requested(payload, name) for name in _METADATA_FIELDS)


def _metadata_field_requested(
    payload: CreateTaskInput | UpdateTaskInput,
    field_name: str,
) -> bool:
    if isinstance(payload, UpdateTaskInput):
        return payload.provides(field_name)
    return getattr(payload, field_name) is not None


def _date_text(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.date().isoformat()
