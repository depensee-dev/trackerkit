import httpx
import pytest

from trackerkit.contracts.auth import GitHubAuthConfig
from trackerkit.contracts.config import ExecutionOptions
from trackerkit.domain.enums import ConnectionErrorKind, Provider
from trackerkit.domain.errors import ClientClosedError
from trackerkit.providers.github.errors import GitHubForbiddenError, raise_github_error
from trackerkit.providers.github.transport import GitHubTransport


def _transport(handler) -> GitHubTransport:
    transport = GitHubTransport(GitHubAuthConfig(access_token="secret"))
    transport._client = httpx.AsyncClient(
        base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )
    return transport


@pytest.mark.asyncio
async def test_list_issues_paginates_and_excludes_pull_requests() -> None:
    requested_pages = []

    def handler(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["page"])
        requested_pages.append(page)
        if page == 1:
            return httpx.Response(
                200,
                json=[
                    {"id": 1, "number": 1},
                    {"id": 2, "number": 2, "pull_request": {}},
                ],
                headers={"Link": '<https://api.github.com/page=2>; rel="next"'},
            )
        return httpx.Response(200, json=[{"id": 3, "number": 3}])

    transport = _transport(handler)
    issues = await transport.list_issues(
        {"id": 10, "full_name": "octocat/project"},
        {"state": "all"},
        limit=None,
    )
    assert [issue["id"] for issue in issues] == [1, 3]
    assert requested_pages == [1, 2]
    await transport.close()


@pytest.mark.asyncio
async def test_list_issues_honors_limit_after_filtering() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=[
                {"id": 1, "pull_request": {}},
                {"id": 2},
                {"id": 3},
            ],
        )

    transport = _transport(handler)
    issues = await transport.list_issues(
        {"id": 10, "full_name": "octocat/project"},
        {},
        limit=1,
    )
    assert [issue["id"] for issue in issues] == [2]
    await transport.close()


@pytest.mark.asyncio
async def test_parent_issue_404_means_no_parent() -> None:
    transport = _transport(lambda request: httpx.Response(404, json={"message": "Not Found"}))
    assert await transport.get_parent_issue({"full_name": "octocat/project"}, 1) is None
    await transport.close()


@pytest.mark.asyncio
async def test_connection_diagnostic_normalizes_authentication_error() -> None:
    transport = _transport(lambda request: httpx.Response(401, json={"message": "Bad credentials"}))
    diagnostic = await transport.get_connection_diagnostic()
    assert diagnostic.provider is Provider.GITHUB
    assert diagnostic.is_connected is False
    assert diagnostic.error_kind is ConnectionErrorKind.AUTHENTICATION
    assert diagnostic.message is not None
    assert "Bad credentials" in diagnostic.message
    await transport.close()


@pytest.mark.asyncio
async def test_rate_limit_error_contains_retry_after() -> None:
    transport = _transport(
        lambda request: httpx.Response(
            403,
            json={"message": "secondary rate limit"},
            headers={"Retry-After": "17"},
        )
    )
    diagnostic = await transport.get_connection_diagnostic()
    assert diagnostic.is_connected is False
    assert diagnostic.message is not None
    assert "retry after 17 seconds" in diagnostic.message
    await transport.close()


@pytest.mark.asyncio
async def test_delete_issue_posts_graphql_delete_issue_mutation() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["body"] = request.read().decode()
        return httpx.Response(200, json={"data": {"deleteIssue": {"clientMutationId": None}}})

    transport = _transport(handler)
    await transport.delete_issue("I_kwDOA")
    assert seen["path"] == "/graphql"
    assert isinstance(seen["body"], str)
    assert "deleteIssue" in seen["body"]
    assert "I_kwDOA" in seen["body"]
    await transport.close()


@pytest.mark.asyncio
async def test_add_issue_field_values_returns_updated_values() -> None:
    expected = [
        {
            "issue_field_id": 7,
            "issue_field_name": "Priority",
            "data_type": "single_select",
            "single_select_option": {"id": 1, "name": "High"},
        }
    ]
    transport = _transport(lambda request: httpx.Response(200, json=expected))

    result = await transport.add_issue_field_values(
        {"full_name": "octocat/project"}, 42, [{"field_id": 7, "value": "High"}]
    )

    assert result == expected
    await transport.close()


def test_forbidden_error_includes_accepted_permissions() -> None:
    response = httpx.Response(
        403,
        json={"message": "Resource not accessible by personal access token"},
        headers={"X-Accepted-GitHub-Permissions": "issues=write"},
    )

    with pytest.raises(GitHubForbiddenError, match="accepted permissions: issues=write"):
        raise_github_error(response, "POST", "/repos/octocat/project/issues/42/issue-field-values")


@pytest.mark.asyncio
async def test_permission_error_does_not_report_rate_limit_reset() -> None:
    transport = _transport(
        lambda request: httpx.Response(
            403,
            json={"message": "Resource not accessible by personal access token"},
            headers={"X-RateLimit-Remaining": "4999", "X-RateLimit-Reset": "1794422777"},
        )
    )
    diagnostic = await transport.get_connection_diagnostic()
    assert diagnostic.is_connected is False
    assert diagnostic.message is not None
    assert "Resource not accessible" in diagnostic.message
    assert "rate limit" not in diagnostic.message.casefold()
    await transport.close()


@pytest.mark.asyncio
async def test_organization_issue_fields_preserve_forbidden_response() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(
            403,
            json={"message": "Resource not accessible by personal access token"},
            headers={
                "X-RateLimit-Remaining": "4999",
                "X-Accepted-GitHub-Permissions": "issue_fields=read",
            },
        )

    transport = _transport(handler)
    with pytest.raises(GitHubForbiddenError) as error:
        await transport.list_issue_fields(
            {
                "full_name": "depensee-dev/trackerkit",
                "owner": {"login": "depensee-dev", "type": "Organization"},
            }
        )
    assert "Resource not accessible by personal access token" in str(error.value)
    assert "accepted permissions: issue_fields=read" in str(error.value)
    assert seen == ["/orgs/depensee-dev/issue-fields"]
    await transport.close()


@pytest.mark.asyncio
async def test_user_owned_repository_reads_the_authenticated_users_fields() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if request.url.path == "/user":
            return httpx.Response(200, json={"login": "octocat", "id": 1})
        return httpx.Response(
            200,
            json=[{"id": 2, "name": "Priority", "data_type": "single_select", "options": []}],
        )

    transport = _transport(handler)
    fields = await transport.list_issue_fields(
        {
            "full_name": "octocat/project",
            "owner": {"login": "octocat", "type": "User"},
        }
    )
    assert [field["name"] for field in fields] == ["Priority"]
    assert seen == ["/user", "/user/issue-fields"]
    await transport.close()


@pytest.mark.asyncio
async def test_issue_types_are_read_from_the_repository() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(200, json=[{"id": 1, "name": "Bug", "is_enabled": True}])

    transport = _transport(handler)
    types = await transport.list_issue_types(
        {
            "full_name": "depensee-dev/trackerkit",
            "owner": {"login": "depensee-dev", "type": "Organization"},
        }
    )
    assert types[0]["name"] == "Bug"
    assert seen == ["/repos/depensee-dev/trackerkit/issue-types"]
    await transport.close()


@pytest.mark.asyncio
async def test_network_error_preserves_exception_type() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("")

    transport = _transport(handler)
    diagnostic = await transport.get_connection_diagnostic()
    assert diagnostic.is_connected is False
    assert diagnostic.message is not None
    assert "ReadTimeout" in diagnostic.message
    await transport.close()


@pytest.mark.asyncio
async def test_close_waits_for_active_request_and_rejects_new_requests() -> None:
    import asyncio

    started = asyncio.Event()
    release = asyncio.Event()

    async def handler(request: httpx.Request) -> httpx.Response:
        started.set()
        await release.wait()
        return httpx.Response(200, json={"login": "octocat"})

    transport = _transport(handler)
    operation = asyncio.create_task(transport.get_current_user())
    await started.wait()
    closing = asyncio.create_task(transport.close())
    await asyncio.sleep(0)
    assert not closing.done()

    release.set()
    await operation
    await closing

    with pytest.raises(ClientClosedError):
        await transport.get_current_user()


@pytest.mark.asyncio
async def test_get_retries_transient_rate_limit() -> None:
    from unittest.mock import AsyncMock, patch

    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, json={"message": "slow down"})
        return httpx.Response(200, json={"login": "octocat"})

    transport = GitHubTransport(
        GitHubAuthConfig(access_token="secret"),
        execution=ExecutionOptions(max_retries=1),
    )
    transport._client = httpx.AsyncClient(
        base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )
    with patch(
        "trackerkit.providers.github.transport.asyncio.sleep",
        new=AsyncMock(),
    ) as sleep:
        user = await transport.get_current_user()

    assert user == {"login": "octocat"}
    assert calls == 2
    sleep.assert_awaited_once()
    await transport.close()


@pytest.mark.asyncio
async def test_successful_response_with_invalid_json_is_provider_error() -> None:
    from trackerkit.domain.errors import ProviderError

    transport = _transport(lambda request: httpx.Response(200, text="not-json"))

    with pytest.raises(ProviderError, match="invalid JSON"):
        await transport.get_current_user()
    await transport.close()


@pytest.mark.asyncio
async def test_issue_fields_not_found_still_means_empty_catalog() -> None:
    transport = _transport(lambda request: httpx.Response(404, json={"message": "Not Found"}))

    fields = await transport.list_issue_fields(
        {
            "full_name": "octocat/project",
            "owner": {"login": "octocat", "type": "Organization"},
        }
    )

    assert fields == []
    await transport.close()
