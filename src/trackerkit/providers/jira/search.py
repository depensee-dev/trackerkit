from abc import ABC, abstractmethod
from typing import Any

from jira import JIRA

from trackerkit.domain.errors import ProviderCapabilityError
from trackerkit.domain.results import TaskCount
from trackerkit.providers.jira.config import JiraDeployment


class JiraIssueSearch(ABC):
    @abstractmethod
    def search(
        self,
        client: JIRA,
        jql: str,
        fields: str,
        limit: int | None,
        *,
        bounded: bool,
    ) -> list[Any]:
        raise NotImplementedError

    @abstractmethod
    def count(self, client: JIRA, jql: str, *, bounded: bool) -> TaskCount:
        raise NotImplementedError


class JiraCloudSearch(JiraIssueSearch):
    def search(
        self,
        client: JIRA,
        jql: str,
        fields: str,
        limit: int | None,
        *,
        bounded: bool,
    ) -> list[Any]:
        self._require_bounded(bounded)
        return list(
            client.enhanced_search_issues(
                jql_str=jql,
                maxResults=False if limit is None else limit,
                fields=fields,
            )
        )

    def count(self, client: JIRA, jql: str, *, bounded: bool) -> TaskCount:
        self._require_bounded(bounded)
        return TaskCount(
            value=client.approximate_issue_count(jql_str=jql),
            is_exact=False,
        )

    @staticmethod
    def _require_bounded(bounded: bool) -> None:
        if not bounded:
            raise ProviderCapabilityError(
                "Jira Cloud search and count require at least one restrictive task filter "
                "(project, assignee, status, or updated_since)."
            )


class JiraDataCenterSearch(JiraIssueSearch):
    def search(
        self,
        client: JIRA,
        jql: str,
        fields: str,
        limit: int | None,
        *,
        bounded: bool,
    ) -> list[Any]:
        return list(
            client.search_issues(
                jql,
                startAt=0,
                maxResults=False if limit is None else limit,
                validate_query=True,
                fields=fields,
            )
        )

    def count(self, client: JIRA, jql: str, *, bounded: bool) -> TaskCount:
        result = client.search_issues(
            jql,
            startAt=0,
            maxResults=0,
            fields="id",
            json_result=True,
        )
        if isinstance(result, dict):
            return TaskCount(value=int(result.get("total", 0)))
        return TaskCount(value=int(getattr(result, "total", 0) or 0))


def select_jira_search(client: JIRA, deployment: JiraDeployment) -> JiraIssueSearch:
    is_cloud = (
        client.deploymentType == "Cloud"
        if deployment is JiraDeployment.AUTO
        else deployment is JiraDeployment.CLOUD
    )
    if is_cloud:
        return JiraCloudSearch()
    return JiraDataCenterSearch()
