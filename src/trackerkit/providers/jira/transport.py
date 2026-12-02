import logging
from collections.abc import Callable
from typing import Any, TypeVar
from urllib.parse import quote

import httpx
from jira import JIRA
from jira.exceptions import JIRAError
from requests.exceptions import RequestException

from trackerkit._execution import SyncSdkExecutor
from trackerkit.contracts.auth import JiraAuthConfig
from trackerkit.contracts.config import ConnectionOptions, ExecutionOptions
from trackerkit.domain.enums import Provider
from trackerkit.domain.errors import ConfigurationError, ProviderError, get_error_kind
from trackerkit.domain.models import ConnectionDiagnostic
from trackerkit.domain.results import TaskCount
from trackerkit.providers.jira.config import JiraDeployment, JiraOptions
from trackerkit.providers.jira.errors import (
    raise_jira_error,
    raise_jira_http_error,
    raise_jira_project_creation_error,
)
from trackerkit.providers.jira.search import select_jira_search

T = TypeVar("T")
_logger = logging.getLogger("trackerkit.providers.jira")


class JiraTransport:
    def __init__(
        self,
        config: JiraAuthConfig,
        options: JiraOptions | None = None,
        connection: ConnectionOptions | None = None,
        execution: ExecutionOptions | None = None,
    ) -> None:
        self._config = config
        self._options = options or JiraOptions()
        self._connection = connection or ConnectionOptions()
        self._execution = execution or ExecutionOptions()
        if self._execution.max_concurrency not in (None, 1):
            raise ConfigurationError("Jira supports max_concurrency=1 per client.")
        self._client: JIRA | None = None
        self._http_client: httpx.Client | None = None
        self._executor = SyncSdkExecutor()

    def _get_client(self) -> JIRA:
        if self._client is None:
            detect_deployment = self._options.deployment is JiraDeployment.AUTO
            auth: dict[str, Any]
            if self._config.api_token:
                auth = {"basic_auth": (self._config.email, self._config.api_token)}
            else:
                auth = {"token_auth": self._config.access_token}
            self._client = JIRA(
                options={"server": self._config.base_url.rstrip("/")},
                validate=False,
                get_server_info=detect_deployment,
                max_retries=self._execution.max_retries,
                timeout=self._connection.timeout_seconds,
                **auth,
            )
            if self._options.deployment is JiraDeployment.CLOUD:
                self._client.deploymentType = "Cloud"
            elif self._options.deployment is JiraDeployment.DATA_CENTER:
                self._client.deploymentType = "Data Center"
        return self._client

    def _get_http_client(self) -> httpx.Client:
        if self._http_client is None:
            headers = {"Accept": "application/json", "Content-Type": "application/json"}
            auth = None
            if self._config.api_token:
                auth = httpx.BasicAuth(self._config.email or "", self._config.api_token)
            else:
                headers["Authorization"] = f"Bearer {self._config.access_token}"
            self._http_client = httpx.Client(
                base_url=f"{self._config.base_url.rstrip('/')}/",
                timeout=self._connection.timeout_seconds,
                headers=headers,
                auth=auth,
            )
        return self._http_client

    async def _call(self, func: Callable[[JIRA], T]) -> T:
        try:
            return await self._executor.run(lambda: func(self._get_client()))
        except JIRAError as error:
            raise_jira_error(error)
        except (RequestException, httpx.HTTPError) as error:
            raise ProviderError(f"Jira transport failed: {error}") from error

    async def close(self) -> None:
        def close_clients() -> None:
            client = self._client
            http_client = self._http_client
            self._client = None
            self._http_client = None
            if client is not None:
                client.close()
            if http_client is not None:
                http_client.close()

        await self._executor.close(close_clients)

    async def check_connection(self) -> bool:
        diagnostic = await self.get_connection_diagnostic()
        return diagnostic.is_connected

    async def get_connection_diagnostic(self) -> ConnectionDiagnostic:
        try:
            await self._call(lambda client: client.myself)
        except Exception as error:
            return ConnectionDiagnostic(
                provider=Provider.JIRA,
                is_connected=False,
                error_kind=get_error_kind(error),
                message=str(error),
                error_type=type(error).__name__,
            )
        return ConnectionDiagnostic(provider=Provider.JIRA, is_connected=True)

    async def get_issue(self, task_id: str, fields: str) -> Any:
        return await self._call(lambda client: client.issue(task_id, fields=fields))

    async def search_issues(
        self,
        jql: str,
        fields: str,
        limit: int | None,
        *,
        bounded: bool,
    ) -> list[Any]:
        if limit is not None and limit <= 0:
            return []
        return await self._call(
            lambda client: select_jira_search(client, self._options.deployment).search(
                client,
                jql,
                fields,
                limit,
                bounded=bounded,
            )
        )

    async def count_issues(self, jql: str, *, bounded: bool) -> TaskCount:
        return await self._call(
            lambda client: select_jira_search(client, self._options.deployment).count(
                client,
                jql,
                bounded=bounded,
            )
        )

    async def create_issue(self, fields: dict[str, Any]) -> Any:
        return await self._call(lambda client: client.create_issue(fields=fields))

    async def update_issue_fields(self, issue: Any, fields: dict[str, Any]) -> None:
        await self._call(lambda _: issue.update(fields=fields))

    async def set_issue_parent(self, task_id: str, parent_task_id: str) -> None:
        issue = await self.get_issue(task_id, "parent")
        await self.update_issue_fields(issue, {"parent": {"id": parent_task_id}})

    async def get_issue_key(self, task_id: str) -> str:
        issue = await self.get_issue(task_id, "key")
        return str(issue.key)

    async def list_transitions(self, issue: Any) -> list[dict[str, Any]]:
        return await self._call(lambda client: client.transitions(issue))

    async def transition_issue(self, issue: Any, transition: str) -> None:
        await self._call(lambda client: client.transition_issue(issue, transition))

    async def list_comments(self, task_id: str) -> list[Any]:
        return await self._call(lambda client: client.comments(task_id))

    async def add_comment(self, task_id: str, body: str) -> Any:
        return await self._call(lambda client: client.add_comment(task_id, body))

    async def list_priorities(self) -> list[Any]:
        return await self._call(lambda client: client.priorities())

    async def list_project_issue_types(self, project_id: str) -> list[Any]:
        return await self._call(lambda client: client.project_issue_types(project_id))

    async def delete_issue(self, issue: Any) -> None:
        await self._call(lambda _: issue.delete())

    async def delete_issue_by_id(self, task_id: str) -> None:
        await self._call(lambda client: client.delete_issue(task_id))

    async def get_issue_link(self, relation_id: str) -> Any:
        return await self._call(lambda client: client.issue_link(relation_id))

    async def create_issue_link(
        self,
        link_type_name: str,
        source_task_id: str,
        target_task_id: str,
    ) -> str | None:
        source_issue_key = await self.get_issue_key(source_task_id)
        target_issue_key = await self.get_issue_key(target_task_id)
        response = await self._call(
            lambda client: client.create_issue_link(
                link_type_name,
                source_issue_key,
                target_issue_key,
            )
        )
        status_code = getattr(response, "status_code", None)
        try:
            payload = response.json()
        except ValueError:
            payload = None
        _logger.debug(
            "Jira create_issue_link type=%s source=%s target=%s status=%s",
            link_type_name,
            source_issue_key,
            target_issue_key,
            status_code,
        )
        if payload is None:
            return None
        relation_id = payload.get("id")
        return str(relation_id) if relation_id is not None else None

    async def delete_issue_link(self, relation_id: str) -> None:
        await self._call(lambda client: client.delete_issue_link(relation_id))

    async def get_projects(self) -> list[Any]:
        return await self._call(lambda client: client.projects())

    async def get_project(self, project_id: str) -> Any:
        return await self._call(lambda client: client.project(project_id))

    async def create_project(self, key: str, name: str) -> str:
        try:
            return await self._call(lambda client: client.create_project(key=key, name=name))
        except RuntimeError as error:
            raise_jira_project_creation_error(error)

    async def update_project(self, project_id: str, data: dict[str, Any]) -> None:
        def _put(_: JIRA) -> None:
            response = self._get_http_client().put(
                f"rest/api/2/project/{quote(str(project_id), safe='')}",
                json=data,
            )
            if response.status_code >= 400:
                raise_jira_http_error(response)

        await self._call(_put)

    async def delete_project(self, project_id: str) -> None:
        await self._call(lambda client: client.delete_project(project_id))
