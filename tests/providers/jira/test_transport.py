import threading
from unittest.mock import Mock, patch

import pytest

from trackerkit.contracts.auth import JiraAuthConfig
from trackerkit.providers.jira.config import JiraDeployment, JiraOptions
from trackerkit.providers.jira.transport import JiraTransport


@pytest.mark.asyncio
async def test_sdk_creation_and_auth_run_in_worker_thread() -> None:
    captured = {}
    sdk = Mock()
    sdk.deploymentType = "Cloud"

    def factory(**kwargs):
        captured.update(kwargs)
        captured["thread_id"] = threading.get_ident()
        return sdk

    transport = JiraTransport(
        JiraAuthConfig(
            base_url="https://jira.example.com",
            email="user@example.com",
            api_token="token",
        )
    )
    with patch("trackerkit.providers.jira.transport.JIRA", factory):
        diagnostic = await transport.get_connection_diagnostic()
        await transport.close()

    assert diagnostic.is_connected
    assert captured["basic_auth"] == ("user@example.com", "token")
    assert captured["get_server_info"] is True
    assert captured["thread_id"] != threading.get_ident()
    sdk.close.assert_called_once()


@pytest.mark.asyncio
async def test_explicit_cloud_uses_bearer_without_server_info_request() -> None:
    captured = {}
    sdk = Mock()
    sdk.deploymentType = "Data Center"

    def factory(**kwargs):
        captured.update(kwargs)
        return sdk

    transport = JiraTransport(
        JiraAuthConfig(base_url="https://jira.example.com", access_token="pat"),
        JiraOptions(deployment=JiraDeployment.CLOUD),
    )
    with patch("trackerkit.providers.jira.transport.JIRA", factory):
        await transport.get_connection_diagnostic()

    assert captured["token_auth"] == "pat"
    assert captured["get_server_info"] is False
    assert sdk.deploymentType == "Cloud"
    await transport.close()


@pytest.mark.asyncio
async def test_update_project_uses_owned_http_client() -> None:
    sdk = Mock()
    http = Mock()
    http.put.return_value = Mock(status_code=200)
    transport = JiraTransport(
        JiraAuthConfig(base_url="https://jira.example.com", access_token="pat")
    )
    transport._client = sdk
    transport._http_client = http

    await transport.update_project("10001", {"name": "Updated"})

    http.put.assert_called_once_with(
        "rest/api/2/project/10001",
        json={"name": "Updated"},
    )
    sdk._get_url.assert_not_called()
    sdk._session.assert_not_called()
    await transport.close()


@pytest.mark.asyncio
async def test_explicit_data_center_uses_bearer_and_legacy_search() -> None:
    captured = {}
    sdk = Mock()
    sdk.deploymentType = "Cloud"
    sdk.search_issues.return_value = []

    def factory(**kwargs):
        captured.update(kwargs)
        return sdk

    transport = JiraTransport(
        JiraAuthConfig(base_url="https://jira.example.com", access_token="pat"),
        JiraOptions(deployment=JiraDeployment.DATA_CENTER),
    )
    with patch("trackerkit.providers.jira.transport.JIRA", factory):
        await transport.get_connection_diagnostic()
        await transport.search_issues(
            "order by updated DESC",
            "summary",
            None,
            bounded=False,
        )

    assert captured["token_auth"] == "pat"
    assert captured["get_server_info"] is False
    assert sdk.deploymentType == "Data Center"
    sdk.search_issues.assert_called_once_with(
        "order by updated DESC",
        startAt=0,
        maxResults=False,
        validate_query=True,
        fields="summary",
    )
    sdk.enhanced_search_issues.assert_not_called()
    await transport.close()
