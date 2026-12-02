from unittest.mock import Mock

import pytest

from trackerkit.domain.errors import ProviderCapabilityError
from trackerkit.domain.results import TaskCount
from trackerkit.providers.jira.config import JiraDeployment
from trackerkit.providers.jira.search import select_jira_search


def test_cloud_search_uses_enhanced_api_and_limit() -> None:
    client = Mock(deploymentType="Cloud")
    client.enhanced_search_issues.return_value = ["issue"]
    client.approximate_issue_count.return_value = 7
    search = select_jira_search(client, JiraDeployment.AUTO)

    result = search.search(client, "project = 10000", "summary", 25, bounded=True)
    count = search.count(client, "project = 10000", bounded=True)

    assert result == ["issue"]
    client.enhanced_search_issues.assert_called_once_with(
        jql_str="project = 10000",
        maxResults=25,
        fields="summary",
    )
    assert count == TaskCount(value=7, is_exact=False)
    client.approximate_issue_count.assert_called_once_with(jql_str="project = 10000")


@pytest.mark.parametrize("operation", ["search", "count"])
def test_cloud_rejects_unbounded_jql(operation: str) -> None:
    client = Mock(deploymentType="Cloud")
    search = select_jira_search(client, JiraDeployment.AUTO)

    with pytest.raises(ProviderCapabilityError, match="restrictive task filter"):
        if operation == "search":
            search.search(client, "order by updated DESC", "summary", None, bounded=False)
        else:
            search.count(client, "order by updated DESC", bounded=False)

    client.enhanced_search_issues.assert_not_called()
    client.approximate_issue_count.assert_not_called()


def test_data_center_search_uses_legacy_api_and_exact_total() -> None:
    client = Mock(deploymentType="Data Center")
    client.search_issues.side_effect = [["issue"], {"total": 17}]
    search = select_jira_search(client, JiraDeployment.AUTO)

    result = search.search(client, "order by updated DESC", "summary", None, bounded=False)
    count = search.count(client, "order by updated DESC", bounded=False)

    assert result == ["issue"]
    assert count == TaskCount(value=17)
    assert client.search_issues.call_args_list[0].kwargs == {
        "startAt": 0,
        "maxResults": False,
        "validate_query": True,
        "fields": "summary",
    }
    assert client.search_issues.call_args_list[1].kwargs == {
        "startAt": 0,
        "maxResults": 0,
        "fields": "id",
        "json_result": True,
    }


def test_explicit_cloud_deployment_does_not_depend_on_server_info() -> None:
    client = Mock(deploymentType=None)
    search = select_jira_search(client, JiraDeployment.CLOUD)
    client.approximate_issue_count.return_value = 3

    assert search.count(client, "project = 1", bounded=True) == TaskCount(
        value=3,
        is_exact=False,
    )


def test_auto_detection_without_deployment_type_uses_data_center() -> None:
    client = Mock(deploymentType=None)
    client.search_issues.return_value = {"total": 4}
    search = select_jira_search(client, JiraDeployment.AUTO)

    count = search.count(client, "order by updated DESC", bounded=False)

    assert count == TaskCount(value=4)
    client.search_issues.assert_called_once_with(
        "order by updated DESC",
        startAt=0,
        maxResults=0,
        fields="id",
        json_result=True,
    )
    client.enhanced_search_issues.assert_not_called()
    client.approximate_issue_count.assert_not_called()
