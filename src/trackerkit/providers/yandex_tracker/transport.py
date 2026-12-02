from collections.abc import Callable
from itertools import islice
from typing import Any, TypeVar

from yandex_tracker_client import TrackerClient as YandexSDKClient
from yandex_tracker_client.collections import Links

from trackerkit._execution import SyncSdkExecutor
from trackerkit.contracts.auth import YandexTrackerAuthConfig
from trackerkit.contracts.config import ConnectionOptions, ExecutionOptions
from trackerkit.domain.enums import Provider
from trackerkit.domain.errors import ConfigurationError, get_error_kind
from trackerkit.domain.models import ConnectionDiagnostic
from trackerkit.providers.yandex_tracker.errors import raise_yandex_error

T = TypeVar("T")


class YandexTrackerTransport:
    def __init__(
        self,
        config: YandexTrackerAuthConfig,
        connection: ConnectionOptions | None = None,
        execution: ExecutionOptions | None = None,
    ) -> None:
        self._config = config
        self._connection = connection or ConnectionOptions()
        self._execution = execution or ExecutionOptions()
        if self._execution.max_concurrency not in (None, 1):
            raise ConfigurationError("Yandex Tracker supports max_concurrency=1 per client.")
        self._client: YandexSDKClient | None = None
        self._executor = SyncSdkExecutor()

    def _get_client(self) -> YandexSDKClient:
        if self._client is None:
            retry_delay = 0.1 if self._execution.max_retries else 0
            self._client = YandexSDKClient(
                token=self._config.token,
                iam_token=self._config.iam_token,
                org_id=self._config.org_id,
                cloud_org_id=self._config.cloud_org_id,
                timeout=self._connection.timeout_seconds,
                retries=self._execution.max_retries,
                retries_initial_delay=retry_delay,
                retries_delay_multiplier=2 if self._execution.max_retries else 1,
                retries_delay_upper_limit=2.0 if self._execution.max_retries else 0,
            )
        return self._client

    async def _call(self, func: Callable[[YandexSDKClient], T]) -> T:
        try:
            return await self._executor.run(lambda: func(self._get_client()))
        except Exception as error:
            raise_yandex_error(error)

    async def close(self) -> None:
        def close_client() -> None:
            client = self._client
            self._client = None
            if client is not None:
                client._connection.session.close()

        await self._executor.close(close_client)

    async def check_connection(self) -> bool:
        diagnostic = await self.get_connection_diagnostic()
        return diagnostic.is_connected

    async def get_connection_diagnostic(self) -> ConnectionDiagnostic:
        try:
            await self._call(lambda client: client.myself)
        except Exception as error:
            return ConnectionDiagnostic(
                provider=Provider.YANDEX_TRACKER,
                is_connected=False,
                error_kind=get_error_kind(error),
                message=str(error),
                error_type=type(error).__name__,
            )
        return ConnectionDiagnostic(provider=Provider.YANDEX_TRACKER, is_connected=True)

    async def get_issue(self, task_id: str) -> Any:
        return await self._call(lambda client: client.issues.get(task_id))

    async def find_issues(
        self,
        query: str | None,
        per_page: int,
        limit: int | None = None,
        **kwargs: Any,
    ) -> list[Any]:
        def _materialize(client: YandexSDKClient) -> list[Any]:
            issues = client.issues.find(query, per_page, **kwargs)
            if limit is None:
                return list(issues)
            return list(islice(issues, limit))

        if limit is not None and limit <= 0:
            return []
        return await self._call(_materialize)

    async def count_issues(self, query: str | None, **kwargs: Any) -> int:
        return await self._call(
            lambda client: int(client.issues.find(query, count_only=True, **kwargs))
        )

    async def create_issue(self, data: dict[str, Any]) -> Any:
        return await self._call(lambda client: client.issues.create(**data))

    async def update_issue(self, issue: Any, data: dict[str, Any]) -> None:
        await self._call(lambda _: issue.update(**data))

    async def delete_issue(self, issue: Any) -> None:
        await self._call(lambda _: issue.delete())

    async def list_comments(self, issue: Any) -> list[Any]:
        return await self._call(lambda _: list(issue.comments.get_all()))

    async def create_comment(self, issue: Any, text: str) -> Any:
        return await self._call(lambda _: issue.comments.create(text=text))

    async def list_transitions(self, issue: Any) -> list[Any]:
        return await self._call(lambda _: list(issue.transitions.get_all()))

    async def execute_transition(self, issue: Any, transition: Any) -> None:
        await self._call(lambda _: issue.transitions.execute(transition))

    async def list_priorities(self) -> list[Any]:
        return await self._call(lambda client: list(client.priorities.get_all()))

    async def list_queue_issue_types(self, queue_key: str) -> list[Any]:
        def _load(client: YandexSDKClient) -> list[Any]:
            queue = client.queues.get(queue_key)
            issue_types = queue.issuetypes
            if isinstance(issue_types, list):
                return issue_types
            return list(issue_types)

        return await self._call(_load)

    async def get_issue_links(self, issue: Any) -> list[Any]:
        return await self._call(lambda _: issue.links.get_all())

    async def create_issue_link(
        self,
        source_issue: Any,
        relationship: str,
        target_task_id: str,
    ) -> Any:
        return await self._call(lambda _: source_issue.links.create(relationship, target_task_id))

    async def get_link(self, relation_id: str) -> Any:
        return await self._call(lambda client: Links(client._connection).get(relation_id))

    async def delete_link(self, relation_id: str) -> None:
        link = await self.get_link(relation_id)
        await self._call(lambda _: link.delete())

    async def delete_issue_link(self, issue_id: str, relation_id: str) -> None:
        issue = await self.get_issue(issue_id)
        link = await self._call(lambda _: issue.links.get(relation_id))
        await self._call(lambda _: link.delete())

    async def get_queue(self, project_id: str) -> Any:
        return await self._call(lambda client: client.queues.get(project_id))

    async def list_queues(self) -> list[Any]:
        return await self._call(lambda client: client.queues.get_all())

    async def get_current_user(self) -> Any:
        return await self._call(lambda client: client.myself)

    async def create_queue(self, data: dict[str, Any]) -> Any:
        return await self._call(lambda client: client.queues.create(**data))

    async def update_queue(self, queue: Any, data: dict[str, Any]) -> None:
        await self._call(lambda _: queue.update(**data))

    async def delete_queue(self, queue: Any) -> None:
        await self._call(lambda _: queue.delete())
