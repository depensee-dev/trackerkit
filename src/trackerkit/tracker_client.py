from collections.abc import Awaitable, Callable, Iterable
from typing import TypeVar

from trackerkit._execution import OperationGate
from trackerkit.connection import ConnectionGuard
from trackerkit.contracts.auth import ProviderAuthConfig
from trackerkit.contracts.config import ConnectionOptions, ExecutionOptions, ProviderOptions
from trackerkit.contracts.task_tracker_client import TaskTrackerClient
from trackerkit.domain.enums import Capability, Provider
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
    User,
    Workspace,
)
from trackerkit.domain.results import RelationBatch, TaskCount, TaskWriteResult
from trackerkit.factory.client_factory import TaskTrackerClientFactory

T = TypeVar("T")


class TrackerClient(TaskTrackerClient):
    def __init__(
        self,
        auth: ProviderAuthConfig,
        *,
        options: ProviderOptions | None = None,
        connection: ConnectionOptions | None = None,
        execution: ExecutionOptions | None = None,
    ) -> None:
        self._provider = auth.provider
        self._client = TaskTrackerClientFactory.create(
            auth,
            options=options,
            connection=connection,
            execution=execution,
        )
        self._gate = OperationGate()
        self._connection = ConnectionGuard(
            self._provider,
            connection or ConnectionOptions(),
            self._client.get_connection_diagnostic,
        )

    @property
    def provider(self) -> Provider | str:
        return self._provider

    @property
    def capabilities(self) -> frozenset[Capability]:
        return self._client.capabilities

    def invalidate_connection_cache(self) -> None:
        self._connection.invalidate()

    async def _execute(self, operation: Callable[[], Awaitable[T]]) -> T:
        async with self._gate.operation():
            await self._connection.ensure_connection()
            return await operation()

    async def check_connection(self) -> bool:
        diagnostic = await self.get_connection_diagnostic()
        return diagnostic.is_connected

    async def ensure_connection(self) -> None:
        async with self._gate.operation():
            await self._connection.ensure_connection()

    async def get_connection_diagnostic(self) -> ConnectionDiagnostic:
        async with self._gate.operation():
            return await self._connection.get_connection_diagnostic()

    async def close(self) -> None:
        await self._gate.close(self._client.close)

    async def __aenter__(self) -> "TrackerClient":
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.close()

    async def get_task(self, task_id: str) -> Task:
        return await self._execute(lambda: self._client.get_task(task_id))

    async def list_tasks(self, query: TaskQuery | None = None) -> list[Task]:
        return await self._execute(lambda: self._client.list_tasks(query))

    async def count_tasks(self, query: TaskQuery | None = None) -> TaskCount:
        return await self._execute(lambda: self._client.count_tasks(query))

    async def create_task(self, payload: CreateTaskInput) -> TaskWriteResult:
        return await self._execute(lambda: self._client.create_task(payload))

    async def update_task(self, task_id: str, payload: UpdateTaskInput) -> TaskWriteResult:
        return await self._execute(lambda: self._client.update_task(task_id, payload))

    async def delete_task(self, task_id: str) -> None:
        await self._execute(lambda: self._client.delete_task(task_id))

    async def list_workspaces(self) -> list[Workspace]:
        return await self._execute(self._client.list_workspaces)

    async def get_project(self, project_id: str) -> Project:
        return await self._execute(lambda: self._client.get_project(project_id))

    async def list_projects(self, workspace_id: str | None = None) -> list[Project]:
        return await self._execute(lambda: self._client.list_projects(workspace_id))

    async def create_project(self, payload: CreateProjectInput) -> Project:
        return await self._execute(lambda: self._client.create_project(payload))

    async def update_project(
        self,
        project_id: str,
        payload: UpdateProjectInput,
    ) -> Project:
        return await self._execute(lambda: self._client.update_project(project_id, payload))

    async def delete_project(self, project_id: str) -> None:
        await self._execute(lambda: self._client.delete_project(project_id))

    async def list_users(self) -> list[User]:
        return await self._execute(self._client.list_users)

    async def list_comments(self, task_id: str) -> list[Comment]:
        return await self._execute(lambda: self._client.list_comments(task_id))

    async def create_comment(self, payload: CreateCommentInput) -> Comment:
        return await self._execute(lambda: self._client.create_comment(payload))

    async def list_relations(self, task_id: str) -> list[Relation]:
        return await self._execute(lambda: self._client.list_relations(task_id))

    async def list_relations_many(self, task_ids: Iterable[str]) -> RelationBatch:
        return await self._execute(lambda: self._client.list_relations_many(task_ids))

    async def create_relation(self, payload: CreateRelationInput) -> Relation:
        return await self._execute(lambda: self._client.create_relation(payload))

    async def update_relation(
        self,
        relation_id: str,
        payload: UpdateRelationInput,
    ) -> Relation:
        return await self._execute(lambda: self._client.update_relation(relation_id, payload))

    async def delete_relation(self, relation_id: str) -> None:
        await self._execute(lambda: self._client.delete_relation(relation_id))
